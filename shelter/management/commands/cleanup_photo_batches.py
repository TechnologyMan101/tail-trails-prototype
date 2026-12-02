from django.core.management.base import BaseCommand

from shelter.transfers import cleanup_transfers
from shelter.photo_batches import cleanup_expired_batches
from shelter.branding_uploads import cleanup_expired_branding_sessions


class Command(BaseCommand):
    help = "Delete expired animal-photo and branding upload sessions and their private files."

    def handle(self, *args, **options):
        transfers_removed = cleanup_transfers()
        removed = cleanup_expired_batches()
        branding_removed = cleanup_expired_branding_sessions()
        self.stdout.write(
            f"Photo batch cleanup complete ({removed} expired batch(es), {branding_removed} branding session(s), {transfers_removed} transfer session(s) removed)"
        )
