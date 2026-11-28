import logging
from dataclasses import dataclass
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import Customer
from shop.models import Order, Payment
from shop.policies import assess_return_eligibility
from shop.services import get_order_for_customer

from .models import RefundRequest
from .tools import ORDER_NUMBER_RE

logger = logging.getLogger(__name__)

STAFF_ROLES = (Customer.Role.SUPPORT_AGENT, Customer.Role.ADMIN)
MAX_REASON_CHARS = 500
MAX_NOTE_CHARS = 300
MAX_OPEN_REQUESTS = 3


class RefundError(Exception):
    code = "refund_error"

    def __init__(self, message=""):
        super().__init__(message)
        self.message = message


class NotAllowed(RefundError):
    code = "not_allowed"


class AlreadyDecided(RefundError):
    code = "already_decided"


class CannotRefund(RefundError):
    code = "cannot_refund"


class NoteRequired(RefundError):
    code = "note_required"


@dataclass(frozen=True)
class RequestOutcome:
    request: RefundRequest | None = None
    error: str = ""
    message: str = ""


def _fail(error, message):
    return RequestOutcome(error=error, message=message)


def open_refund_request(user, thread_id, args):
    """একটা অনুরোধ তৈরি করে (PENDING)। কখনো টাকা ছোঁয় না।

    Idempotent: গ্রাফ resume হলে approval node আবার চলে, তাই একই thread_id-র
    অনুরোধ থাকলে নতুন না বানিয়ে সেটাই ফেরত দেয়।
    """
    existing = RefundRequest.objects.filter(graph_thread_id=thread_id, customer=user).first()
    if existing:
        return RequestOutcome(request=existing)

    number = str(args.get("order_number") or "").strip().upper()
    reason = str(args.get("reason") or "").strip()[:MAX_REASON_CHARS]
    if not ORDER_NUMBER_RE.match(number):
        return _fail("invalid_order_number", "Order numbers look like ORD-XXXXXXXX.")
    if not reason:
        return _fail("reason_required", "A short reason from the customer is required.")

    try:
        order = get_order_for_customer(user, number)          # মালিকানা: Step 4-এর "এক দরজা"
    except Order.DoesNotExist:
        return _fail("order_not_found",
                     "No order with this number was found on this customer's account.")

    eligibility = assess_return_eligibility(order)
    if not eligibility["can_submit_return_request"]:
        return _fail("not_eligible", f"This order is not eligible ({eligibility['reason_code']}).")
    if not eligibility["payment_received"]:
        return _fail("no_payment_to_refund", "No completed payment was found for this order.")
    if order.refund_requests.filter(status=RefundRequest.Status.APPROVED).exists():
        return _fail("already_refunded", "A refund was already approved for this order.")
    if order.refund_requests.filter(status=RefundRequest.Status.PENDING).exists():
        return _fail("already_pending", "A refund request for this order is already under review.")
    open_count = RefundRequest.objects.filter(
        customer=user, status=RefundRequest.Status.PENDING
    ).count()
    if open_count >= MAX_OPEN_REQUESTS:
        return _fail("too_many_open_requests",
                     "This customer already has several refund requests under review.")

    amount = sum(
        (p.amount for p in order.payments.all() if p.status == Payment.Status.PAID),
        Decimal("0.00"),
    )
    try:
        with transaction.atomic():
            request = RefundRequest.objects.create(
                order=order, customer=user, reason=reason, amount=amount,
                eligibility=eligibility, graph_thread_id=thread_id,
            )
    except IntegrityError:        # একই মুহূর্তে আরেকটা এসে গেছে: DB-র constraint আটকেছে
        return _fail("already_pending", "A refund request for this order is already under review.")
    return RequestOutcome(request=request)


@transaction.atomic
def decide_refund_request(public_id, staff_user, *, approve, note=""):
    """Staff-এর সিদ্ধান্ত। DB-তে এটাই চূড়ান্ত।"""
    if not staff_user.is_authenticated or staff_user.role not in STAFF_ROLES:
        raise NotAllowed("Only support staff can decide refund requests.")

    refund = (
        RefundRequest.objects.select_for_update(of=("self",))     # একই অনুরোধে দুই সিদ্ধান্ত নয়
        .select_related("order").get(public_id=public_id)
    )
    if refund.customer_id == staff_user.id:
        raise NotAllowed("You cannot decide your own request.")
    if refund.status != RefundRequest.Status.PENDING:
        raise AlreadyDecided("This request has already been decided.")

    note = (note or "").strip()[:MAX_NOTE_CHARS]
    if not approve and not note:
        raise NoteRequired("A note is required when rejecting (the customer will see it).")

    if approve:
        paid = list(refund.order.payments.select_for_update().filter(status=Payment.Status.PAID))
        if not paid:
            raise CannotRefund("There is no completed payment left to refund for this order.")
        for payment in paid:
            # বাস্তবে এখানে payment gateway-কে ডাকা হয়, idempotency key = refund.public_id
            payment.status = Payment.Status.REFUNDED
            payment.save(update_fields=["status"])

    refund.status = RefundRequest.Status.APPROVED if approve else RefundRequest.Status.REJECTED
    refund.decided_by = staff_user
    refund.decided_at = timezone.now()
    refund.decision_note = note
    refund.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
    return refund


def link_request_to_conversation(public_id, user, conversation):
    """অনুরোধটাকে কথোপকথনের সাথে জোড়া (শুধু নিজের অনুরোধ, শুধু একবার)।"""
    return RefundRequest.objects.filter(
        public_id=public_id, customer=user, conversation__isnull=True
    ).update(conversation=conversation)