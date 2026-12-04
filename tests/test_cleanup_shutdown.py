import signal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase

from shelter.management.commands import run_photo_batch_cleanup as worker


class CleanupShutdownTests(SimpleTestCase):
    def test_stop_during_wait_runs_one_final_sweep(self):
        stdout = StringIO()
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signal=sig):
                original_handler = signal.getsignal(sig)
                with (
                    patch.object(worker, "call_command") as cleanup,
                    patch.object(worker, "close_old_connections"),
                    patch.object(
                        worker.time, "sleep", side_effect=lambda _: signal.raise_signal(sig)
                    ) as wait,
                ):
                    call_command("run_photo_batch_cleanup", stdout=stdout)

                wait.assert_called_once_with(1)
                self.assertEqual(cleanup.call_count, 2)
                for call in cleanup.call_args_list:
                    self.assertEqual(call.args, ("cleanup_photo_batches",))
                self.assertIs(signal.getsignal(sig), original_handler)

        self.assertIn("running final expired-upload sweep", stdout.getvalue())
        self.assertIn("Cleanup service stopped.", stdout.getvalue())

    def test_stop_during_sweep_finishes_without_waiting_for_next_interval(self):
        with (
            patch.object(worker, "close_old_connections"),
            patch.object(worker.time, "sleep", side_effect=AssertionError("Unexpected wait")) as wait,
            patch.object(worker, "call_command") as cleanup,
        ):
            def sweep_then_stop(*args, **kwargs):
                if cleanup.call_count == 1:
                    signal.raise_signal(signal.SIGTERM)

            cleanup.side_effect = sweep_then_stop
            call_command("run_photo_batch_cleanup", stdout=StringIO())

        self.assertEqual(cleanup.call_count, 2)
        wait.assert_not_called()