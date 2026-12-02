from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts.models import Customer
from shop.models import Payment, Product
from support.models import RefundRequest
from support.tests.test_tools import make_order
from django.test import override_settings


class StaffApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rahim = Customer.objects.create_user("rahim@test.com", "Pass!12345")
        cls.staff = Customer.objects.create_user(
            "staff@test.com", "Pass!12345", role=Customer.Role.SUPPORT_AGENT)
        cls.product = Product.objects.create(sku="T-1", name="Item", price=100, stock=5)
        cls.order = make_order(cls.rahim, cls.product, "ORD-RAHIM001",
                               status="delivered", delivered_days_ago=2)
        cls.req = RefundRequest.objects.create(
            order=cls.order, customer=cls.rahim, reason="cracked",
            amount=Decimal("200.00"), graph_thread_id="secret-thread-1")
        cls.url = f"/api/staff/refund-requests/{cls.req.public_id}/decision/"

    def setUp(self):
        cache.clear()

    def login(self, user):
        self.client.force_authenticate(user)

    # ---- কে ঢুকতে পারে ----
    def test_anonymous_and_customers_are_forbidden(self):
        self.assertEqual(self.client.get("/api/staff/refund-requests/").status_code, 403)
        self.login(self.rahim)
        self.assertEqual(self.client.get("/api/staff/refund-requests/").status_code, 403)
        with patch("support.staff_views.notify_customer") as notify:
            response = self.client.post(self.url, {"decision": "approve"}, format="json")
        self.assertEqual(response.status_code, 403)
        notify.assert_not_called()
        self.assertEqual(RefundRequest.objects.get().status, "pending")

    def test_staff_sees_the_queue_without_internal_fields(self):
        self.login(self.staff)
        response = self.client.get("/api/staff/refund-requests/?status=pending")
        self.assertEqual(response.status_code, 200)
        item = response.data["results"][0]
        self.assertEqual((item["order_number"], item["customer_email"]),
                         ("ORD-RAHIM001", "rahim@test.com"))
        self.assertNotIn("secret-thread-1", response.content.decode())
        self.assertNotIn("graph_thread_id", response.content.decode())
        self.assertEqual(self.client.get("/api/staff/refund-requests/?status=approved")
                         .data["results"], [])

    # ---- সিদ্ধান্ত ----
    def test_approve_refunds_and_triggers_exactly_one_notification(self):
        self.login(self.staff)
        with patch("support.staff_views.notify_customer", return_value="sent") as notify:
            response = self.client.post(self.url, {"decision": "approve", "note": "ok"}, format="json")
            again = self.client.post(self.url, {"decision": "reject", "note": "x"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.data["status"], response.data["customer_notification"]),
                         ("approved", "sent"))
        self.assertEqual(response.data["decided_by"], "staff@test.com")
        self.assertEqual(Payment.objects.get(order=self.order).status, "refunded")
        self.assertEqual(again.status_code, 409)                     # দ্বিতীয় সিদ্ধান্ত অচল
        notify.assert_called_once_with(self.req.pk)

    def test_rejection_needs_a_note(self):
        self.login(self.staff)
        with patch("support.staff_views.notify_customer") as notify:
            response = self.client.post(self.url, {"decision": "reject"}, format="json")
        self.assertEqual(response.status_code, 400)
        notify.assert_not_called()
        self.assertEqual(RefundRequest.objects.get().status, "pending")

    def test_staff_cannot_decide_their_own_request(self):
        order = make_order(self.staff, self.product, "ORD-STAFF001",
                           status="delivered", delivered_days_ago=1)
        own = RefundRequest.objects.create(order=order, customer=self.staff, reason="x",
                                           amount=Decimal("200.00"))
        self.login(self.staff)
        response = self.client.post(f"/api/staff/refund-requests/{own.public_id}/decision/",
                                    {"decision": "approve"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_nothing_left_to_refund_is_a_conflict(self):
        Payment.objects.filter(order=self.order).update(status="refunded")
        self.login(self.staff)
        response = self.client.post(self.url, {"decision": "approve"}, format="json")
        self.assertEqual((response.status_code, response.data["code"]), (409, "cannot_refund"))

    def test_unknown_request_is_404(self):
        self.login(self.staff)
        response = self.client.post(
            "/api/staff/refund-requests/00000000-0000-0000-0000-000000000000/decision/",
            {"decision": "approve"}, format="json")
        self.assertEqual(response.status_code, 404)

    @override_settings(NOTIFY_INLINE=False)
    def test_notification_is_only_queued_when_inline_notify_is_off(self):
        self.login(self.staff)
        with patch("support.staff_views.notify_customer") as notify:
            response = self.client.post(self.url, {"decision": "approve"}, format="json")
        self.assertEqual(response.data["customer_notification"], "queued")
        notify.assert_not_called()
        self.assertEqual(RefundRequest.objects.get().notify_status, "waiting")