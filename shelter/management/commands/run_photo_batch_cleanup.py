import signal
import time

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import close_old_connections


class Command(BaseCommand):
    help = "Clean expired uploads periodically and once more on graceful shutdown."

    def handle(self, *args, **options):
        interval = max(1, settings.PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES)
        stopping = False

        def request_stop(signum, frame):
            # Leave database and file operations to the main loop.
            nonlocal stopping
            stopping = True

        handlers = {
            sig: signal.signal(sig, request_stop)
            for sig in (signal.SIGTERM, signal.SIGINT)
        }
        try:
            self.stdout.write(
                f"Photo batch cleanup service ready (every {interval} minute(s))"
            )
            while not stopping:
                self.sweep()
                deadline = time.monotonic() + interval * 60
                while not stopping:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    time.sleep(min(1, remaining))

            self.stdout.write("Cleanup service stopping; running final expired-upload sweep.")
            self.sweep()
            self.stdout.write("Cleanup service stopped.")
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)

    def sweep(self):
        close_old_connections()
        call_command("cleanup_photo_batches", stdout=self.stdout, stderr=self.stderr)
