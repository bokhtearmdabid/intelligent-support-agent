from rest_framework import serializers

from .models import RefundRequest


class StaffRefundRequestSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    order_number = serializers.CharField(source="order.order_number", read_only=True)
    customer_email = serializers.EmailField(source="customer.email", read_only=True)
    decided_by = serializers.SerializerMethodField()
    note = serializers.CharField(source="decision_note", read_only=True)

    class Meta:
        model = RefundRequest
        fields = ("id", "order_number", "customer_email", "amount", "reason",
                  "eligibility", "status", "created_at", "decided_by",
                  "decided_at", "note", "notify_status")
        read_only_fields = fields

    def get_decided_by(self, obj):
        return obj.decided_by.email if obj.decided_by else None


class DecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approve", "reject"])
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["decision"] == "reject" and not attrs["note"].strip():
            raise serializers.ValidationError(
                {"note": "A note is required when rejecting. The customer will see it."}
            )
        return attrs