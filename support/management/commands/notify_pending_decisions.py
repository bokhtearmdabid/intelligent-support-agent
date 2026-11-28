from django.core.management.base import BaseCommand

from support.approvals import notify_customer
from support.models import RefundRequest


class Command(BaseCommand):
    help = "Send missing customer notifications for decided refund requests."

    def add_arguments(self, parser):
        parser.add_argument("--reset-stuck", action="store_true",
                            help="Treat 'sending' as 'waiting' (use only if no notify is running).")

    def handle(self, *args, **options):
        if options["reset_stuck"]:
            n = RefundRequest.objects.filter(
                notify_status=RefundRequest.Notify.SENDING
            ).update(notify_status=RefundRequest.Notify.WAITING)
            self.stdout.write(f"Reset {n} stuck request(s).")
        pending = RefundRequest.objects.filter(
            status__in=[RefundRequest.Status.APPROVED, RefundRequest.Status.REJECTED],
            notify_status=RefundRequest.Notify.WAITING,
        )
        for refund in pending:
            self.stdout.write(f"{refund.public_id}: {notify_customer(refund.pk)}")