from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APITestCase

from accounts.models import Customer
from shop.models import Product
from support.graph import NotResumable
from support.llm import LLMResult
from support.models import ChatMessage, RefundRequest, SupportConversation
from support.approvals import notify_customer
from support.refunds import decide_refund_request
from support.tests.test_tools import make_order


class NotifyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rahim = Customer.objects.create_user("rahim@test.com", "Pass!12345")
        cls.staff = Customer.objects.create_user(
            "staff@test.com", "Pass!12345", role=Customer.Role.SUPPORT_AGENT)
        cls.product = Product.objects.create(sku="T-1", name="Item", price=100, stock=5)

    def decided(self, number="ORD-RAHIM001", approve=True, note="ok"):
        order = make_order(self.rahim, self.product, number, status="delivered", delivered_days_ago=1)
        self.conv = SupportConversation.objects.create(customer=self.rahim)
        req = RefundRequest.objects.create(
            order=order, customer=self.rahim, conversation=self.conv, reason="x",
            amount=Decimal("200.00"), graph_thread_id=f"t-{number}")
        return decide_refund_request(req.public_id, self.staff, approve=approve, note=note)

    def test_llm_message_is_posted_once_for_the_request_customer(self):
        req = self.decided()
        result = LLMResult(text="Approved!", model_name="m", prompt_version="v5")
        with patch("support.approvals.resume_agent", return_value=result) as resume:
            self.assertEqual(notify_customer(req.pk), "sent")
            self.assertEqual(notify_customer(req.pk), "skipped")      # দ্বিতীয়বার কিছু নয়
        resume.assert_called_once_with(self.rahim, req.graph_thread_id)   # customer হিসেবে
        message = ChatMessage.objects.get(conversation=self.conv)
        self.assertEqual((message.role, message.content, message.intent),
                         ("assistant", "Approved!", "decision"))
        req.refresh_from_db()
        self.assertEqual(req.notify_status, "sent")

    def test_template_is_used_when_the_graph_cannot_resume(self):
        req = self.decided()
        with patch("support.approvals.resume_agent", side_effect=NotResumable("gone")):
            self.assertEqual(notify_customer(req.pk), "sent")
        content = ChatMessage.objects.get(conversation=self.conv).content
        self.assertIn("ORD-RAHIM001", content)
        self.assertIn("approved", content)

    def test_rejection_template_shows_the_staff_note(self):
        req = self.decided(number="ORD-RAHIM002", approve=False, note="Item was used")
        with patch("support.approvals.resume_agent", side_effect=RuntimeError("llm down")):
            notify_customer(req.pk)
        self.assertIn("Item was used", ChatMessage.objects.get(conversation=self.conv).content)

    def test_failed_posting_goes_back_to_waiting_for_a_retry(self):
        req = self.decided()
        with patch("support.approvals.resume_agent", return_value=None), \
             patch("support.approvals._post_message", side_effect=RuntimeError("db")):
            self.assertEqual(notify_customer(req.pk), "failed")
        req.refresh_from_db()
        self.assertEqual(req.notify_status, "waiting")

    def test_undecided_request_is_never_notified(self):
        order = make_order(self.rahim, self.product, "ORD-RAHIM003", status="delivered", delivered_days_ago=1)
        req = RefundRequest.objects.create(order=order, customer=self.rahim, reason="x",
                                           amount=Decimal("200.00"))
        with patch("support.approvals.resume_agent") as resume:
            self.assertEqual(notify_customer(req.pk), "skipped")
        resume.assert_not_called()


class ChatLinksRequestTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rahim = Customer.objects.create_user("rahim@test.com", "Pass!12345")
        cls.karim = Customer.objects.create_user("karim@test.com", "Pass!12345")
        product = Product.objects.create(sku="T-1", name="Item", price=100, stock=5)
        cls.mine = RefundRequest.objects.create(
            order=make_order(cls.rahim, product, "ORD-RAHIM001", status="delivered", delivered_days_ago=1),
            customer=cls.rahim, reason="x", amount=Decimal("200.00"))
        cls.theirs = RefundRequest.objects.create(
            order=make_order(cls.karim, product, "ORD-KARIM001", status="delivered", delivered_days_ago=1),
            customer=cls.karim, reason="x", amount=Decimal("200.00"))

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.rahim)

    def post(self, request_id):
        result = LLMResult(text="pending", prompt_version="v5", pending_request=str(request_id))
        with patch("support.views.run_agent", return_value=result):
            return self.client.post("/api/chat/", {"message": "refund"}, format="json")

    def test_pending_request_is_linked_to_the_new_conversation(self):
        response = self.post(self.mine.public_id)
        self.assertEqual(response.data["pending_request"], str(self.mine.public_id))
        self.mine.refresh_from_db()
        self.assertEqual(str(self.mine.conversation.public_id), str(response.data["conversation_id"]))

    def test_someone_elses_request_cannot_be_linked(self):
        self.post(self.theirs.public_id)
        self.theirs.refresh_from_db()
        self.assertIsNone(self.theirs.conversation)