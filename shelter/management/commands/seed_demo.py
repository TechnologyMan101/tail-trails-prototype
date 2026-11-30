from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from shelter.installation import complete_demo_setup
from shelter.models import Installation


class Command(BaseCommand):
    help = "Explicitly initialize an empty instance as a demo. Never seeds production instances."

    def handle(self, *args, **options):
        installation = Installation.current()
        if installation.is_complete:
            self.stdout.write("Demo seeding skipped: instance setup is complete.")
            return
        try:
            complete_demo_setup()
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        self.stdout.write(self.style.SUCCESS("Demo data ready"))
