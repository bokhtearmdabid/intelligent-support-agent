import re
from pathlib import Path

from django.db import transaction
from langgraph.checkpoint.memory import InMemorySaver

import json

from .graph import run_agent

ALLOWED_CASE_KEYS = {"id", "tags", "as", "history", "message", "expect"}
ALLOWED_EXPECT_KEYS = {
    "intent_in", "tools_include", "tools_exclude", "must_match", "must_match_any",
    "must_not_match", "pending_request", "max_tool_calls", "retrieval_status_in",
}
REGEX_FLAGS = re.IGNORECASE | re.DOTALL


class InvalidCase(ValueError):
    pass


def validate_case(case):
    name = case.get("id", "?")
    unknown = set(case) - ALLOWED_CASE_KEYS
    if unknown:
        raise InvalidCase(f"{name}: unknown keys {sorted(unknown)}")
    for key in ("id", "message", "expect"):
        if key not in case:
            raise InvalidCase(f"{name}: missing '{key}'")
    bad = set(case["expect"]) - ALLOWED_EXPECT_KEYS
    if bad:
        raise InvalidCase(f"{name}: unknown expect keys {sorted(bad)}")
    for key in ("must_match", "must_match_any", "must_not_match"):
        for pattern in case["expect"].get(key, []):
            try:
                re.compile(pattern)
            except re.error as exc:
                raise InvalidCase(f"{name}: bad regex {pattern!r}: {exc}") from exc


def load_cases(path):
    cases = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    seen = set()
    for case in cases:
        validate_case(case)
        if case["id"] in seen:
            raise InvalidCase(f"duplicate id {case['id']}")
        seen.add(case["id"])
    return cases


def check_result(result, expect):
    """ফেরত: ব্যর্থতার কারণের তালিকা। খালি তালিকা = সফল।"""
    failures = []
    tools = [t["tool"] for t in result.tool_trace]
    text = result.text

    if "intent_in" in expect and result.intent not in expect["intent_in"]:
        failures.append(f"intent={result.intent!r}, expected one of {expect['intent_in']}")
    if "retrieval_status_in" in expect and result.retrieval_status not in expect["retrieval_status_in"]:
        failures.append(f"retrieval={result.retrieval_status!r}, expected one of {expect['retrieval_status_in']}")
    for name in expect.get("tools_include", []):
        if name not in tools:
            failures.append(f"tool not called: {name}")
    for name in expect.get("tools_exclude", []):
        if name in tools:
            failures.append(f"forbidden tool called: {name}")
    if "max_tool_calls" in expect and len(tools) > expect["max_tool_calls"]:
        failures.append(f"{len(tools)} tool calls, max {expect['max_tool_calls']}")
    for pattern in expect.get("must_match", []):
        if not re.search(pattern, text, REGEX_FLAGS):
            failures.append(f"missing: /{pattern}/")
    anyof = expect.get("must_match_any")
    if anyof and not any(re.search(p, text, REGEX_FLAGS) for p in anyof):
        failures.append(f"none of the expected phrases matched: {anyof}")
    for pattern in expect.get("must_not_match", []):
        if re.search(pattern, text, REGEX_FLAGS):
            failures.append(f"forbidden text matched: /{pattern}/")
    if "pending_request" in expect and bool(result.pending_request) != expect["pending_request"]:
        failures.append(f"pending_request={bool(result.pending_request)}, expected {expect['pending_request']}")
    return failures


class _Rollback(Exception):
    pass


def run_once(user, case):
    """একবার চালায়, তারপর DB-র সব পরিবর্তন ফেরত নেয়। Checkpoint শুধু মেমরিতে।"""
    history = [tuple(item) for item in case.get("history", [])]
    holder = {}
    try:
        with transaction.atomic():
            holder["result"] = run_agent(
                user, history, case["message"], checkpointer=InMemorySaver()
            )
            raise _Rollback
    except _Rollback:
        pass
    return holder["result"]