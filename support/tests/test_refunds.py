from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import Customer
from shop.models import Payment, Product
from support.models import RefundRequest
from support.refunds import (
    AlreadyDecided, CannotRefund, NotAllowed, NoteRequired,
    decide_refund_request, open_refund_request,
)
from support.tests.test_tools import make_order

ARGS = {"order_number": "ORD-RAHIM001", "reason": "screen cracked on arrival"}


class RefundBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rahim = Customer.objects.create_user("rahim@test.com", "Pass!12345")
        cls.karim = Customer.objects.create_user("karim@test.com", "Pass!12345")
        cls.staff = Customer.objects.create_user(
            "staff@test.com", "Pass!12345", role=Customer.Role.SUPPORT_AGENT)
        cls.product = Product.objects.create(sku="T-1", name="Item", price=100, stock=5)
        cls.order = make_order(cls.rahim, cls.product, "ORD-RAHIM001",
                               status="delivered", delivered_days_ago=2, txn="BKASH-1")
        cls.karim_order = make_order(cls.karim, cls.product, "ORD-KARIM001",
                                     status="delivered", delivered_days_ago=2, txn="NAGAD-1")

    def pending(self, order=None, customer=None):
        return RefundRequest.objects.create(
            order=order or self.order, customer=customer or self.rahim,
            reason="x", amount=Decimal("200.00"))


class OpenRequestTests(RefundBase):
    def test_creates_a_pending_request_and_never_touches_the_payment(self):
        outcome = open_refund_request(self.rahim, "t1", ARGS)
        req = outcome.request
        self.assertEqual((req.status, req.amount, req.graph_thread_id),
                         ("pending", Decimal("200.00"), "t1"))
        self.assertTrue(req.eligibility["can_submit_return_request"])
        self.assertEqual(Payment.objects.get(order=self.order).status, "paid")

    def test_same_thread_returns_the_same_request(self):
        first = open_refund_request(self.rahim, "t1", ARGS).request
        second = open_refund_request(self.rahim, "t1", ARGS).request
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(RefundRequest.objects.count(), 1)

    def test_order_number_is_normalized(self):
        args = {**ARGS, "order_number": "  ord-rahim001 "}
        self.assertIsNotNone(open_refund_request(self.rahim, "t1", args).request)

    def test_rejections(self):
        cases = [
            ({**ARGS, "order_number": "ORD-KARIM001"}, "order_not_found"),   # অন্যের order
            ({**ARGS, "order_number": "ORD-NOSUCH01"}, "order_not_found"),
            ({**ARGS, "order_number": "'; DROP TABLE x;--"}, "invalid_order_number"),
            ({**ARGS, "reason": "   "}, "reason_required"),
        ]
        for args, code in cases:
            self.assertEqual(open_refund_request(self.rahim, f"t-{code}-{args['order_number']}", args).error,
                             code, args)
        self.assertEqual(RefundRequest.objects.count(), 0)

    def test_expired_and_undelivered_orders_are_not_eligible(self):
        make_order(self.rahim, self.product, "ORD-OLD00001", status="delivered", delivered_days_ago=40)
        make_order(self.rahim, self.product, "ORD-SHIP0001", status="shipped")
        for number in ("ORD-OLD00001", "ORD-SHIP0001"):
            outcome = open_refund_request(self.rahim, number, {**ARGS, "order_number": number})
            self.assertEqual(outcome.error, "not_eligible", number)

    def test_unpaid_order_has_nothing_to_refund(self):
        Payment.objects.filter(order=self.order).update(status="pending")
        self.assertEqual(open_refund_request(self.rahim, "t1", ARGS).error, "no_payment_to_refund")

    def test_duplicate_and_already_refunded(self):
        open_refund_request(self.rahim, "t1", ARGS)
        self.assertEqual(open_refund_request(self.rahim, "t2", ARGS).error, "already_pending")
        RefundRequest.objects.update(status="approved")
        self.assertEqual(open_refund_request(self.rahim, "t3", ARGS).error, "already_refunded")

    def test_open_request_limit_per_customer(self):
        for i in range(3):
            order = make_order(self.rahim, self.product, f"ORD-LIM0000{i}",
                               status="delivered", delivered_days_ago=1)
            self.pending(order=order)
        outcome = open_refund_request(self.rahim, "t9", ARGS)
        self.assertEqual(outcome.error, "too_many_open_requests")

    def test_database_blocks_two_pending_requests_for_one_order(self):
        self.pending()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.pending()


class DecisionTests(RefundBase):
    def test_approval_refunds_the_payment_and_records_who_decided(self):
        req = self.pending()
        decided = decide_refund_request(req.public_id, self.staff, approve=True, note="ok")
        self.assertEqual(decided.status, "approved")
        self.assertEqual((decided.decided_by, decided.decision_note), (self.staff, "ok"))
        self.assertIsNotNone(decided.decided_at)
        self.assertEqual(Payment.objects.get(order=self.order).status, "refunded")

    def test_rejection_requires_a_note_and_leaves_payment_alone(self):
        req = self.pending()
        with self.assertRaises(NoteRequired):
            decide_refund_request(req.public_id, self.staff, approve=False, note="  ")
        decided = decide_refund_request(req.public_id, self.staff, approve=False, note="Item was used")
        self.assertEqual(decided.status, "rejected")
        self.assertEqual(Payment.objects.get(order=self.order).status, "paid")

    def test_second_decision_is_refused(self):
        req = self.pending()
        decide_refund_request(req.public_id, self.staff, approve=True)
        with self.assertRaises(AlreadyDecided):
            decide_refund_request(req.public_id, self.staff, approve=False, note="x")
        self.assertEqual(RefundRequest.objects.get().status, "approved")

    def test_customers_cannot_decide(self):
        req = self.pending()
        for user in (self.rahim, self.karim):
            with self.assertRaises(NotAllowed):
                decide_refund_request(req.public_id, user, approve=True)
        self.assertEqual(RefundRequest.objects.get().status, "pending")

    def test_staff_cannot_decide_their_own_request(self):
        order = make_order(self.staff, self.product, "ORD-STAFF001",
                           status="delivered", delivered_days_ago=1)
        req = self.pending(order=order, customer=self.staff)
        with self.assertRaises(NotAllowed):
            decide_refund_request(req.public_id, self.staff, approve=True)

    def test_approval_fails_if_nothing_is_left_to_refund(self):
        req = self.pending()
        Payment.objects.filter(order=self.order).update(status="refunded")
        with self.assertRaises(CannotRefund):
            decide_refund_request(req.public_id, self.staff, approve=True)
        self.assertEqual(RefundRequest.objects.get().status, "pending")      # rollback