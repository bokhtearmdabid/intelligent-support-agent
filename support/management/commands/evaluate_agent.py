import json
import time
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.models import Customer
from shop.models import Order
from support.evaluation import check_result, load_cases, run_once
from support.llm import LLMUnavailable

DEFAULT_FILE = Path(__file__).resolve().parents[2] / "eval" / "agent_eval.json"


class Command(BaseCommand):
    help = "Run the evaluation cases against the real LLM. Leaves no data behind (DB rollback)."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=str(DEFAULT_FILE))
        parser.add_argument("--trials", type=int, default=1, help="Runs per case (LLM is non-deterministic).")
        parser.add_argument("--tag", action="append", help="Only cases with this tag (repeatable).")
        parser.add_argument("--id", action="append", dest="ids", help="Only this case id (repeatable).")
        parser.add_argument("--pause", type=float, default=0.0, help="Seconds between LLM runs (rate limits).")
        parser.add_argument("--min-pass", type=float, default=None,
                            help="Exit with an error if the case pass rate is below this (0-1).")
        parser.add_argument("--show", action="store_true", help="Print the answer of failing cases.")
        parser.add_argument("--prepare", action="store_true",
                            help="Reset ORD-DEMO0001's delivery date to 3 days ago first.")

    def handle(self, *args, **options):
        w = self.stdout.write
        cases = load_cases(options["file"])
        if options["tag"]:
            cases = [c for c in cases if set(c.get("tags", [])) & set(options["tag"])]
        if options["ids"]:
            cases = [c for c in cases if c["id"] in options["ids"]]
        if not cases:
            raise CommandError("No cases selected.")

        if options["prepare"]:
            changed = Order.objects.filter(order_number="ORD-DEMO0001").update(
                delivered_at=timezone.now() - timedelta(days=3))
            if not changed:
                raise CommandError("Seed data missing. Run: python manage.py seed_demo_data")

        users = {}
        for email in {c.get("as") for c in cases}:
            if email is None:
                users[None] = AnonymousUser()
                continue
            try:
                users[email] = Customer.objects.get(email=email)
            except Customer.DoesNotExist:
                raise CommandError(f"No customer {email}. Run seed_demo_data.")

        report, by_tag = [], defaultdict(lambda: [0, 0])      # tag -> [pass, total]
        passed_cases = valid_cases = error_cases = 0
        first = True
        for case in cases:
            outcomes = []                                      # (status, failures, result)
            for _ in range(options["trials"]):
                if not first and options["pause"]:
                    time.sleep(options["pause"])
                first = False
                try:
                    result = run_once(users[case.get("as")], case)
                except LLMUnavailable:
                    outcomes.append(("error", ["LLM unavailable"], None))
                    continue
                failures = check_result(result, case["expect"])
                outcomes.append(("pass" if not failures else "fail", failures, result))

            valid = [o for o in outcomes if o[0] != "error"]
            wins = sum(1 for o in valid if o[0] == "pass")
            if not valid:
                status = "ERROR"
                error_cases += 1
            else:
                status = "PASS" if wins == len(valid) else "FAIL"
                valid_cases += 1
                passed_cases += status == "PASS"
                for tag in case.get("tags", []):
                    by_tag[tag][1] += 1
                    by_tag[tag][0] += status == "PASS"

            line = f"{status:<5} {case['id']:<36} {wins}/{len(valid)}"
            tags = ",".join(case.get("tags", []))
            if status == "PASS":
                w(f"{line}  [{tags}]")
            elif status == "ERROR":
                w(self.style.WARNING(f"{line}  [{tags}]  (LLM unavailable: not counted)"))
            else:
                w(self.style.ERROR(f"{line}  [{tags}]"))
                reasons = {r for o in valid if o[0] == "fail" for r in o[1]}
                for reason in sorted(reasons):
                    w(f"        - {reason}")
                if options["show"]:
                    failing = next(o for o in valid if o[0] == "fail")
                    w(f"        answer: {failing[2].text[:600]!r}")

            report.append({
                "id": case["id"], "tags": case.get("tags", []), "status": status,
                "trials": [{"status": s, "failures": f,
                            "answer": r.text if r else None,
                            "intent": r.intent if r else None,
                            "tools": [t["tool"] for t in r.tool_trace] if r else None,
                            "tokens": [r.input_tokens, r.output_tokens] if r else None}
                           for s, f, r in outcomes],
            })

        rate = passed_cases / valid_cases if valid_cases else 0.0
        w("\n== by tag ==")
        for tag, (ok, total) in sorted(by_tag.items()):
            w(f"  {tag:<10} {ok}/{total}")
        w(f"\ncases passed: {passed_cases}/{valid_cases}  ({rate:.0%})   "
          f"llm-errors: {error_cases}   trials per case: {options['trials']}")

        stamp = timezone.now().strftime("%Y%m%d-%H%M%S")
        out = Path(settings.BASE_DIR) / "support" / "eval" / "reports" / f"{stamp}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"model": settings.LLM_MODEL, "trials": options["trials"],
                                   "pass_rate": rate, "cases": report},
                                  ensure_ascii=False, indent=2), encoding="utf-8")
        w(f"report: {out}")

        if options["min_pass"] is not None and rate < options["min_pass"]:
            raise CommandError(f"Pass rate {rate:.0%} is below {options['min_pass']:.0%}")