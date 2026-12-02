import math
from collections import Counter

from django.conf import settings

from .models import ChatMessage


def percentile(sorted_values, p):
    if not sorted_values:
        return None
    index = max(0, math.ceil(p / 100 * len(sorted_values)) - 1)
    return sorted_values[index]


def build_usage_report(since):
    rows = list(
        ChatMessage.objects.filter(role=ChatMessage.Role.ASSISTANT, created_at__gte=since)
        .values("intent", "retrieval_status", "input_tokens", "output_tokens",
                "latency_ms", "tool_calls", "prompt_version")
    )
    tokens_in = sum(r["input_tokens"] or 0 for r in rows)
    tokens_out = sum(r["output_tokens"] or 0 for r in rows)
    latencies = sorted(r["latency_ms"] for r in rows if r["latency_ms"] is not None)
    rag = Counter(r["retrieval_status"] for r in rows)
    answerable = rag["ok"] + rag["empty"]
    return {
        "messages": len(rows),
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "unrecorded_usage": sum(1 for r in rows if r["input_tokens"] is None),
        "latency_p50_ms": percentile(latencies, 50),
        "latency_p95_ms": percentile(latencies, 95),
        "by_intent": dict(Counter(r["intent"] or "-" for r in rows)),
        "by_prompt_version": dict(Counter(r["prompt_version"] or "-" for r in rows)),
        "retrieval": dict(rag),
        "empty_retrieval_rate": rag["empty"] / answerable if answerable else None,
        "tools": dict(Counter(t["tool"] for r in rows for t in (r["tool_calls"] or []))),
        "estimated_cost": (tokens_in / 1e6 * settings.LLM_PRICE_INPUT_PER_M
                           + tokens_out / 1e6 * settings.LLM_PRICE_OUTPUT_PER_M),
    }