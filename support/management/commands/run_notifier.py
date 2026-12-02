import signal
import time

from django.core.management.base import BaseCommand

from support.approvals import process_waiting


class Command(BaseCommand):
    help = "Background worker: sends refund-decision notifications (DB outbox pattern)."

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=float, default=5.0)
        parser.add_argument("--once", action="store_true", help="Process once and exit.")

    def handle(self, *args, **options):
        self._stop = False

        def stop(signum, frame):
            self._stop = True                       # ভদ্রভাবে থামা (Docker SIGTERM পাঠায়)

        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, stop)

        self.stdout.write("notifier started")
        while not self._stop:
            sent = process_waiting()
            if sent:
                self.stdout.write(f"sent {sent} notification(s)")
            if options["once"]:
                break
            time.sleep(options["interval"])
        self.stdout.write("notifier stopped")