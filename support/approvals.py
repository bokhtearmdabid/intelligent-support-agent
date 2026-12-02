import logging

from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from .graph import resume_agent
from .models import ChatMessage, RefundRequest, SupportConversation

logger = logging.getLogger(__name__)


def _template(refund):
    order = refund.order.order_number
    if refund.status == RefundRequest.Status.APPROVED:
        return (f"আপনার রিফান্ড অনুরোধ (অর্ডার {order}) আমাদের সাপোর্ট টিম অনুমোদন করেছে। / "
                f"Your refund request for order {order} has been approved by our support team.")
    note = f" কারণ / Reason: {refund.decision_note}" if refund.decision_note else ""
    return (f"আপনার রিফান্ড অনুরোধ (অর্ডার {order}) অনুমোদন করা হয়নি। / "
            f"Your refund request for order {order} was not approved.{note}")


def _resume_or_none(refund):
    if not refund.graph_thread_id:
        return None
    try:
        return resume_agent(refund.customer, refund.graph_thread_id)    # customer হিসেবে, staff নয়
    except Exception:
        # LLM বন্ধ, checkpoint নেই, যা-ই হোক: customer যেন নীরব না থাকে
        logger.warning("Resume failed for refund request %s; using template notice",
                       refund.public_id, exc_info=True)
        return None


def _post_message(refund, result):
    if refund.conversation_id is None:
        logger.warning("Refund request %s has no conversation; nothing to post", refund.public_id)
        return
    with transaction.atomic():
        ChatMessage.objects.create(
            conversation_id=refund.conversation_id,
            role=ChatMessage.Role.ASSISTANT,
            content=result.text if result else _template(refund),
            model_name=result.model_name if result else "",
            prompt_version=result.prompt_version if result else "",
            intent="decision",
        )
        SupportConversation.objects.filter(pk=refund.conversation_id).update(
            updated_at=timezone.now()
        )


def notify_customer(pk):
    """সিদ্ধান্তের পর customer-কে জানায়। ফেরত: "sent" | "skipped" | "failed"। Idempotent।"""
    claimed = RefundRequest.objects.filter(
        pk=pk,
        status__in=[RefundRequest.Status.APPROVED, RefundRequest.Status.REJECTED],
        notify_status=RefundRequest.Notify.WAITING,
    ).update(notify_status=RefundRequest.Notify.SENDING)          # atomic "দাবি"
    if not claimed:
        return "skipped"

    refund = RefundRequest.objects.select_related("customer", "order").get(pk=pk)
    try:
        _post_message(refund, _resume_or_none(refund))
    except Exception:
        logger.exception("Could not notify customer for refund request %s", refund.public_id)
        RefundRequest.objects.filter(pk=pk).update(notify_status=RefundRequest.Notify.SENDING, notify_claimed_at=timezone.now())
        return "failed"

    RefundRequest.objects.filter(pk=pk).update(notify_status=RefundRequest.Notify.SENT)
    return "sent"

STUCK_AFTER = timedelta(minutes=10)


def process_waiting():
    """অপেক্ষমাণ সব সিদ্ধান্তের বিজ্ঞপ্তি পাঠায়। ফেরত: কতটা গেল।"""
    # মাঝপথে মরা প্রক্রিয়ার আটকে-থাকা "sending" ফিরিয়ে আনা
    RefundRequest.objects.filter(
        notify_status=RefundRequest.Notify.SENDING,
        notify_claimed_at__lt=timezone.now() - STUCK_AFTER,
    ).update(notify_status=RefundRequest.Notify.WAITING)

    pks = list(RefundRequest.objects.filter(
        status__in=[RefundRequest.Status.APPROVED, RefundRequest.Status.REJECTED],
        notify_status=RefundRequest.Notify.WAITING,
    ).values_list("pk", flat=True))
    return sum(1 for pk in pks if notify_customer(pk) == "sent")