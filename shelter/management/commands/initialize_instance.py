from django.core.management.base import BaseCommand
from shelter.installation import setup_code
from shelter.models import Installation


class Command(BaseCommand):
    help = (
        "Prepare one-time setup and display its access code while setup is incomplete."
    )

    def handle(self, *args, **options):
        installation = Installation.current()
        if installation.is_complete:
            self.stdout.write("Instance setup is complete.")
            return
        self.stdout.write(
            "Open /setup in your browser to choose Demo or New production instance."
        )
        self.stdout.write("Setup access code: " + setup_code(installation))
