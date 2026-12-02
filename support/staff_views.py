from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.viewsets import ReadOnlyModelViewSet

from accounts.permissions import IsSupportStaff

from .approvals import notify_customer
from .models import RefundRequest
from .refunds import (
    AlreadyDecided, CannotRefund, NotAllowed, NoteRequired, decide_refund_request,
)
from .staff_serializers import DecisionSerializer, StaffRefundRequestSerializer
from django.conf import settings


class RefundRequestViewSet(ReadOnlyModelViewSet):
    """Support staff-এর অনুরোধ-তালিকা ও সিদ্ধান্ত। customer এখানে ঢুকতে পারে না।"""
    permission_classes = [IsSupportStaff]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "staff"
    serializer_class = StaffRefundRequestSerializer
    lookup_field = "public_id"

    def get_queryset(self):
        qs = RefundRequest.objects.select_related("order", "customer", "decided_by")
        status = self.request.query_params.get("status")
        if status in RefundRequest.Status.values:
            qs = qs.filter(status=status)
        return qs

    @action(detail=True, methods=["post"], url_path="decision")
    def decision(self, request, public_id=None):
        refund = self.get_object()
        body = DecisionSerializer(data=request.data)
        body.is_valid(raise_exception=True)

        try:
            decided = decide_refund_request(
                refund.public_id, request.user,
                approve=body.validated_data["decision"] == "approve",
                notification = notify_customer(decided.pk) if settings.NOTIFY_INLINE else "queued",
                note=body.validated_data["note"],
            )
        except NotAllowed as exc:
            return Response({"detail": exc.message, "code": exc.code}, status=403)
        except NoteRequired as exc:
            return Response({"detail": exc.message, "code": exc.code}, status=400)
        except (AlreadyDecided, CannotRefund) as exc:
            return Response({"detail": exc.message, "code": exc.code}, status=409)

        # সিদ্ধান্ত commit হয়ে গেছে। এখন (ধীর কাজ) customer-কে জানানো
        notification = notify_customer(decided.pk)
        decided.refresh_from_db()
        data = StaffRefundRequestSerializer(decided).data
        data["customer_notification"] = notification
        return Response(data)