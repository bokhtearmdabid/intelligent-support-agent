from decimal import Decimal

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from accounts.models import Customer
from shop.models import Product
from support.models import RefundRequest, SupportConversation
from support.tests.test_tools import make_order


class CsrfEndpointTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_anonymous_visitors_get_the_cookie_and_nothing_else(self):
        response = self.client.get("/api/auth/csrf/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("csrftoken", response.cookies)
        self.assertNotIn("sessionid", response.cookies)
        self.assertEqual(response.data, {"detail": "CSRF cookie set."})


class ConversationDetailRefundTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rahim = Customer.objects.create_user("rahim@test.com", "Pass!12345")
        cls.product = Product.objects.create(sku="T-1", name="Item", price=100, stock=5)
        cls.conv = SupportConversation.objects.create(customer=cls.rahim, title="refund")
        cls.empty_conv = SupportConversation.objects.create(customer=cls.rahim, title="other")
        cls.order = make_order(cls.rahim, cls.product, "ORD-RAHIM001",
                               status="delivered", delivered_days_ago=2)
        cls.refund = RefundRequest.objects.create(
            order=cls.order, customer=cls.rahim, conversation=cls.conv,
            reason="private reason", amount=Decimal("200.00"),
            graph_thread_id="secret-thread")

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.rahim)

    def get(self, conversation):
        return self.client.get(f"/api/chat/conversations/{conversation.public_id}/")

    def test_detail_lists_refund_requests_without_internal_fields(self):
        response = self.get(self.conv)
        item = response.data["refund_requests"][0]
        self.assertEqual(set(item), {"id", "order_number", "status", "created_at", "decided_at"})
        self.assertEqual((item["order_number"], item["status"]), ("ORD-RAHIM001", "pending"))
        body = response.content.decode()
        for secret in ("secret-thread", "private reason"):
            self.assertNotIn(secret, body)

    def test_a_conversation_without_requests_has_an_empty_list(self):
        self.assertEqual(self.get(self.empty_conv).data["refund_requests"], [])

    def test_query_count_does_not_grow_with_the_number_of_requests(self):
        with CaptureQueriesContext(connection) as before:
            self.get(self.conv)
        for i in range(3):
            order = make_order(self.rahim, self.product, f"ORD-MORE000{i}",
                               status="delivered", delivered_days_ago=1)
            RefundRequest.objects.create(order=order, customer=self.rahim,
                                         conversation=self.conv, reason="x",
                                         amount=Decimal("200.00"))
        with CaptureQueriesContext(connection) as after:
            response = self.get(self.conv)
        self.assertEqual(len(response.data["refund_requests"]), 4)
        self.assertEqual(len(before), len(after))