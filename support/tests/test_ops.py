from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Customer
from shop.models import Product
from support.approvals import process_waiting
from support.llm import LLMResult
from support.models import ChatMessage, RefundRequest, SupportConversation
from support.refunds import open_refund_request
from support.reporting import build_usage_report
from support.tests.test_tools import make_order


class AnonymousGuardTests(SimpleTestCase):
    def test_anonymous_user_cannot_open_a_request(self):
        outcome = open_refund_request(AnonymousUser(), "t1", {"order_number": "ORD-AAAAAAAA", "reason": "x"})
        self.assertEqual(outcome.error, "not_authenticated")


class BudgetTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.rahim = Customer.objects.create_user("rahim@test.com", "Pass!12345")
        self.karim = Customer.objects.create_user("karim@test.com", "Pass!12345")
        self.client.force_authenticate(self.rahim)

    def use(self, user, tokens, hours_ago=0):
        conv, _ = SupportConversation.objects.get_or_create(customer=user)
        msg = ChatMessage.objects.create(conversation=conv, role="assistant", content="x",
                                         input_tokens=tokens, output_tokens=0)
        if hours_ago:
            ChatMessage.objects.filter(pk=msg.pk).update(created_at=timezone.now() - timedelta(hours=hours_ago))

    def post(self):
        with patch("support.views.run_agent", return_value=LLMResult(text="ok", prompt_version="v5")) as run:
            response = self.client.post("/api/chat/", {"message": "hi"}, format="json")
        return response, run

    @override_settings(DAILY_TOKEN_BUDGET=1000)
    def test_over_budget_is_429_and_the_agent_is_never_called(self):
        self.use(self.rahim, 1200)
        response, run = self.post()
        self.assertEqual(response.status_code, 429)
        run.assert_not_called()

    @override_settings(DAILY_TOKEN_BUDGET=1000)
    def test_other_customers_and_old_usage_do_not_count(self):
        self.use(self.karim, 5000)
        self.use(self.rahim, 5000, hours_ago=30)
        response, run = self.post()
        self.assertEqual(response.status_code, 201)
        run.assert_called_once()

    @override_settings(DAILY_TOKEN_BUDGET=0)
    def test_zero_disables_the_limit(self):
        self.use(self.rahim, 10**7)
        self.assertEqual(self.post()[0].status_code, 201)

    def test_the_turn_latency_is_saved_for_reporting(self):
        self.post()
        self.assertIsNotNone(ChatMessage.objects.get(role="assistant").latency_ms)


class ReportTests(TestCase):
    def test_numbers(self):
        user = Customer.objects.create_user("r@test.com", "Pass!12345")
        conv = SupportConversation.objects.create(customer=user)

        def add(**kw):
            return ChatMessage.objects.create(conversation=conv, role="assistant", content="a", **kw)

        add(intent="order", retrieval_status="not_needed", input_tokens=1000, output_tokens=200,
            latency_ms=800, tool_calls=[{"tool": "get_order_status", "args": "{}", "ok": True}])
        add(intent="policy", retrieval_status="ok", input_tokens=3000, output_tokens=300, latency_ms=1200)
        add(intent="policy", retrieval_status="empty")                                  # usage নেই
        ChatMessage.objects.create(conversation=conv, role="user", content="ignored")

        with self.settings(LLM_PRICE_INPUT_PER_M=1.0, LLM_PRICE_OUTPUT_PER_M=2.0):
            report = build_usage_report(timezone.now() - timedelta(days=1))

        self.assertEqual(report["messages"], 3)
        self.assertEqual((report["input_tokens"], report["output_tokens"]), (4000, 500))
        self.assertEqual(report["unrecorded_usage"], 1)
        self.assertEqual(report["by_intent"], {"order": 1, "policy": 2})
        self.assertEqual(report["tools"], {"get_order_status": 1})
        self.assertEqual((report["latency_p50_ms"], report["latency_p95_ms"]), (800, 1200))
        self.assertEqual(report["empty_retrieval_rate"], 0.5)
        self.assertAlmostEqual(report["estimated_cost"], 4000 / 1e6 * 1.0 + 500 / 1e6 * 2.0)


class NotifierTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rahim = Customer.objects.create_user("rahim@test.com", "Pass!12345")
        cls.product = Product.objects.create(sku="T-1", name="Item", price=100, stock=5)

    def decided(self, number, **kw):
        order = make_order(self.rahim, self.product, number, status="delivered", delivered_days_ago=1)
        conv = SupportConversation.objects.create(customer=self.rahim)
        return RefundRequest.objects.create(
            order=order, customer=self.rahim, conversation=conv, reason="x",
            amount=Decimal("200.00"), status="approved", **kw)

    def test_sends_all_waiting_notifications(self):
        a, b = self.decided("ORD-N0000001"), self.decided("ORD-N0000002")
        with patch("support.approvals.resume_agent", return_value=None):      # template-বার্তা
            self.assertEqual(process_waiting(), 2)
            self.assertEqual(process_waiting(), 0)                            # দ্বিতীয়বার কিছু নেই
        for req in (a, b):
            req.refresh_from_db()
            self.assertEqual(req.notify_status, "sent")
        self.assertEqual(ChatMessage.objects.filter(intent="decision").count(), 2)

    def test_stuck_sending_is_reclaimed_but_a_fresh_one_is_left_alone(self):
        stuck = self.decided("ORD-N0000003", notify_status="sending",
                             notify_claimed_at=timezone.now() - timedelta(minutes=15))
        fresh = self.decided("ORD-N0000004", notify_status="sending",
                             notify_claimed_at=timezone.now() - timedelta(minutes=1))
        with patch("support.approvals.resume_agent", return_value=None):
            self.assertEqual(process_waiting(), 1)
        stuck.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual((stuck.notify_status, fresh.notify_status), ("sent", "sending"))