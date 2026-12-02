from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from support.reporting import build_usage_report


class Command(BaseCommand):
    help = "Token, latency, tool and retrieval statistics for the last N days."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7)

    def handle(self, *args, **options):
        r = build_usage_report(timezone.now() - timedelta(days=options["days"]))
        w = self.stdout.write
        w(f"assistant messages : {r['messages']}  (usage not recorded: {r['unrecorded_usage']})")
        w(f"tokens             : in={r['input_tokens']}  out={r['output_tokens']}")
        if settings.LLM_PRICE_INPUT_PER_M or settings.LLM_PRICE_OUTPUT_PER_M:
            w(f"estimated cost     : {r['estimated_cost']:.4f}  (from LLM_PRICE_* in .env)")
        else:
            w("estimated cost     : set LLM_PRICE_INPUT_PER_M / LLM_PRICE_OUTPUT_PER_M in .env")
        w(f"latency            : p50={r['latency_p50_ms']} ms  p95={r['latency_p95_ms']} ms")
        w(f"intents            : {r['by_intent']}")
        w(f"prompt versions    : {r['by_prompt_version']}")
        rate = r["empty_retrieval_rate"]
        w(f"retrieval          : {r['retrieval']}  empty-rate={'-' if rate is None else f'{rate:.0%}'}")
        w(f"tools              : {r['tools']}")