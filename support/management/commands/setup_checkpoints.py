from django.core.management.base import BaseCommand

from support.checkpointing import get_checkpointer


class Command(BaseCommand):
    help = "Create the LangGraph checkpoint tables (run once per database)."

    def handle(self, *args, **options):
        get_checkpointer().setup()
        self.stdout.write(self.style.SUCCESS("Checkpoint tables are ready."))