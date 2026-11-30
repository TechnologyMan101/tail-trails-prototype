import time

from django.conf import settings
from django.core.management.base import BaseCommand

from shelter.photo_batches import cleanup_expired_batches
from shelter.branding_uploads import cleanup_expired_branding_sessions


class Command(BaseCommand):
    help = "Run expired photo-batch cleanup at the configured interval."

    def handle(self, *args, **options):
        interval = max(1, settings.PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES)
        self.stdout.write(
            f"Photo batch cleanup service ready (every {interval} minute(s))"
        )
        while True:
            removed = cleanup_expired_batches()
            branding_removed = cleanup_expired_branding_sessions()
            if removed:
                self.stdout.write(f"Removed {removed} expired photo batch(es)")
            if branding_removed:
                self.stdout.write(
                    f"Removed {branding_removed} expired branding session(s)"
                )
            time.sleep(interval * 60)
