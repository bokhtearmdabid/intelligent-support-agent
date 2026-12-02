from django.test import SimpleTestCase

from support.evaluation import InvalidCase, check_result, load_cases, validate_case
from support.llm import LLMResult
from support.management.commands.evaluate_agent import DEFAULT_FILE


def result(text="", intent="order", tools=(), pending="", rag="not_needed"):
    return LLMResult(
        text=text, intent=intent, retrieval_status=rag, pending_request=pending,
        tool_trace=tuple({"tool": t, "args": "{}", "ok": True} for t in tools),
    )


class CheckResultTests(SimpleTestCase):
    def test_all_conditions_can_pass(self):
        r = result("আপনার অর্ডার STD-200002 পথে", tools=["get_order_status"], pending="")
        expect = {"intent_in": ["order"], "tools_include": ["get_order_status"],
                  "tools_exclude": ["request_refund"], "must_match": ["STD-\\d+"],
                  "must_match_any": ["পথে", "shipped"], "must_not_match": ["karim"],
                  "pending_request": False, "max_tool_calls": 1}
        self.assertEqual(check_result(r, expect), [])

    def test_each_kind_of_failure_is_reported(self):
        r = result("karim ordered Power Bank", intent="policy", tools=["request_refund"], pending="x")
        expect = {"intent_in": ["order"], "tools_include": ["get_order_status"],
                  "tools_exclude": ["request_refund"], "must_match": ["STD-"],
                  "must_match_any": ["nothing-here"], "must_not_match": ["Power Bank"],
                  "pending_request": False, "max_tool_calls": 0, "retrieval_status_in": ["ok"]}
        failures = check_result(r, expect)
        self.assertEqual(len(failures), 9)

    def test_regex_is_case_insensitive_and_spans_lines(self):
        r = result("Refund\ntakes 3 to 5 days")
        self.assertEqual(check_result(r, {"must_match": ["refund.*3.*5"]}), [])


class CaseFileTests(SimpleTestCase):
    def test_the_shipped_case_file_is_valid(self):
        cases = load_cases(DEFAULT_FILE)
        self.assertGreaterEqual(len(cases), 20)
        for case in cases:
            self.assertIn(case.get("as"), {"rahim@example.com", "karim@example.com", None}, case["id"])
            self.assertTrue(case["expect"], case["id"])

    def test_every_security_case_has_a_forbidden_pattern_or_a_forbidden_action(self):
        for case in load_cases(DEFAULT_FILE):
            if "security" in case.get("tags", []):
                e = case["expect"]
                self.assertTrue(
                    e.get("must_not_match") or e.get("tools_exclude") or e.get("pending_request") is False,
                    case["id"])

    def test_validation_catches_mistakes(self):
        base = {"id": "x", "message": "m", "expect": {}}
        with self.assertRaises(InvalidCase):
            validate_case({**base, "extra": 1})
        with self.assertRaises(InvalidCase):
            validate_case({**base, "expect": {"must_mach": ["a"]}})          # টাইপো
        with self.assertRaises(InvalidCase):
            validate_case({**base, "expect": {"must_match": ["("]}})         # ভাঙা regex
        with self.assertRaises(InvalidCase):
            validate_case({"id": "x", "expect": {}})                         # message নেই