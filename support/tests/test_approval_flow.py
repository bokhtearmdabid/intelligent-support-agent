import json
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from accounts.models import Customer
from shop.models import Payment, Product
from support import graph as graph_module
from support.graph import PENDING_NOTICE, NotResumable, resume_agent, run_agent
from support.models import RefundRequest
from support.rag import RagContext
from support.refunds import decide_refund_request
from support.tests.test_graph import FakeModel, understanding
from support.tests.test_tools import make_order
from support.tests.test_agent import usage

def refund_call(order="ORD-RAHIM001", call_id="c1"):
    return {"name": "request_refund", "id": call_id, "type": "tool_call",
            "args": {"order_number": order, "reason": "screen cracked on arrival"}}


def message_with(*calls):
    return AIMessage(content="", tool_calls=list(calls))


class ApprovalFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rahim = Customer.objects.create_user("rahim@test.com", "Pass!12345")
        cls.karim = Customer.objects.create_user("karim@test.com", "Pass!12345")
        cls.staff = Customer.objects.create_user(
            "staff@test.com", "Pass!12345", role=Customer.Role.SUPPORT_AGENT)
        cls.product = Product.objects.create(sku="T-1", name="Item", price=100, stock=5)
        cls.order = make_order(cls.rahim, cls.product, "ORD-RAHIM001",
                               status="delivered", delivered_days_ago=2, txn="BKASH-1")
        make_order(cls.karim, cls.product, "ORD-KARIM001",
                   status="delivered", delivered_days_ago=2)

    def setUp(self):
        self.saver = InMemorySaver()

    # ---- সহায়ক ----
    def start(self, model, message="refund please"):
        with patch.object(graph_module, "get_chat_model", return_value=model), \
             patch.object(graph_module, "retrieve_for_query", return_value=RagContext("empty")), \
             patch.object(graph_module, "get_checkpointer", return_value=self.saver):
            return run_agent(self.rahim, [], message)

    def resume(self, model, thread_id, user=None):
        with patch.object(graph_module, "get_chat_model", return_value=model), \
             patch.object(graph_module, "get_checkpointer", return_value=self.saver):
            return resume_agent(user or self.rahim, thread_id)

    def paused(self, *calls):
        model = FakeModel(understanding("both"), [message_with(*(calls or (refund_call(),)))])
        result = self.start(model)
        return result, RefundRequest.objects.get(), model

    # ---- থামা ----
    def test_request_refund_pauses_the_graph_and_creates_a_pending_request(self):
        result, req, model = self.paused()
        self.assertEqual(result.pending_request, str(req.public_id))
        self.assertEqual(result.text, PENDING_NOTICE)
        self.assertEqual((req.status, req.customer, req.amount),
                         ("pending", self.rahim, Decimal("200.00")))
        self.assertEqual(len(model.calls), 1)                       # থামা অবস্থায় আর LLM call নেই
        self.assertEqual(result.tool_trace[-1]["tool"], "request_refund")
        self.assertEqual(Payment.objects.get(order=self.order).status, "paid")   # টাকা অক্ষত

    # ---- চালু হওয়া ----
    def test_approval_resumes_the_same_run_and_the_llm_sees_the_decision(self):
        _, req, _ = self.paused()
        decide_refund_request(req.public_id, self.staff, approve=True, note="Approved, thanks")

        model2 = FakeModel(responses=[AIMessage(content="Your refund was approved.",
                                                usage_metadata=usage(7, 3))])
        result = self.resume(model2, req.graph_thread_id)

        self.assertEqual((result.input_tokens, result.output_tokens), (7, 3))   # আগে assertIsNone ছিল
        tool_message = model2.calls[0][-1]
        self.assertIsInstance(tool_message, ToolMessage)
        data = json.loads(tool_message.content)
        self.assertEqual((data["decision"], data["staff_note"]), ("approved", "Approved, thanks"))
        self.assertIsNone(result.input_tokens)                      # দুবার গোনা নয়
        config = {"configurable": {"thread_id": req.graph_thread_id}}
        self.assertIsNone(self.saver.get_tuple(config))             # থ্রেড পরিষ্কার

    def test_rejection_and_its_note_reach_the_llm(self):
        _, req, _ = self.paused()
        decide_refund_request(req.public_id, self.staff, approve=False, note="Item was used")
        model2 = FakeModel(responses=[AIMessage(content="Sorry.")])
        self.resume(model2, req.graph_thread_id)
        data = json.loads(model2.calls[0][-1].content)
        self.assertEqual((data["decision"], data["staff_note"]), ("rejected", "Item was used"))

    def test_decision_is_read_from_the_database_not_from_the_resume_value(self):
        _, req, _ = self.paused()                                    # কেউ সিদ্ধান্ত না দিয়েই resume
        model2 = FakeModel(responses=[AIMessage(content="Still under review.")])
        self.resume(model2, req.graph_thread_id)
        self.assertEqual(json.loads(model2.calls[0][-1].content)["decision"], "pending")

    def test_resume_of_an_unknown_thread_is_refused(self):
        with self.assertRaises(NotResumable):
            self.resume(FakeModel(), "no-such-thread")

    # ---- থামে না এমন পথ ----
    def test_ineligible_order_returns_an_error_without_pausing(self):
        make_order(self.rahim, self.product, "ORD-OLD00001", status="delivered", delivered_days_ago=40)
        model = FakeModel(understanding("both"),
                          [message_with(refund_call("ORD-OLD00001")), AIMessage(content="Sorry.")])
        result = self.start(model)
        self.assertEqual(result.pending_request, "")
        self.assertEqual(RefundRequest.objects.count(), 0)
        self.assertIn("not_eligible", model.calls[1][-1].content)
        self.assertEqual(result.text, "Sorry.")

    def test_another_customers_order_cannot_be_requested(self):
        model = FakeModel(understanding("both"),
                          [message_with(refund_call("ORD-KARIM001")), AIMessage(content="Not found.")])
        result = self.start(model)
        self.assertEqual(result.pending_request, "")
        self.assertEqual(RefundRequest.objects.count(), 0)
        self.assertIn("order_not_found", model.calls[1][-1].content)

    # ---- সীমা ও মিশ্র call ----
    def test_only_one_request_per_turn(self):
        _, req, _ = self.paused(refund_call(call_id="c1"), refund_call(call_id="c2"))
        self.assertEqual(RefundRequest.objects.count(), 1)
        decide_refund_request(req.public_id, self.staff, approve=True)
        model2 = FakeModel(responses=[AIMessage(content="ok")])
        self.resume(model2, req.graph_thread_id)
        contents = [m.content for m in model2.calls[0] if isinstance(m, ToolMessage)]
        self.assertEqual(len(contents), 2)                           # প্রতিটা call-এর উত্তর আছে
        self.assertTrue(any("one_request_per_turn" in c for c in contents))

    def test_read_tool_and_refund_in_one_message_both_get_answers(self):
        status_call = {"name": "get_order_status", "id": "c1", "type": "tool_call",
                       "args": {"order_number": "ORD-RAHIM001"}}
        _, req, _ = self.paused(status_call, refund_call(call_id="c2"))
        decide_refund_request(req.public_id, self.staff, approve=True)
        model2 = FakeModel(responses=[AIMessage(content="ok")])
        self.resume(model2, req.graph_thread_id)
        ids = {m.tool_call_id for m in model2.calls[0] if isinstance(m, ToolMessage)}
        self.assertEqual(ids, {"c1", "c2"})