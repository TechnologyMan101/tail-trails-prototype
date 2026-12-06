"""Resumable byte transport, authorization, idempotent saves and expiry cleanup."""

import hashlib
import json
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from .editor_client import EditorClient, EditorTestCase

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.core.management import call_command
from shelter.models import (
    UploadTransfer,
    UploadTransferFile,
    Animal,
    PhotoUploadBatch,
    PendingBrandingUpload,
)
from . import test_django_app as fixtures


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(), PHOTO_WEB_SIZE=(120, 90))

class TransferTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    animal_form_data = fixtures.TailTrailsTests.animal_form_data

    def start(self, purpose="photos", raws=None, token=None):
        raws = raws or [("source.png", fixtures.PNG_BYTES)]
        token = token or uuid.uuid4()
        response = self.client.post(
            reverse("upload_start"),
            json.dumps(
                {
                    "id": str(token),
                    "purpose": purpose,
                    "files": [
                        {"name": name, "size": len(raw), "type": "image/png"}
                        for name, raw in raws
                    ],
                }
            ),
            content_type="application/json",
        )
        return response

    def send(self, state, raw=fixtures.PNG_BYTES, offset=0, digest=None):
        return self.client.post(
            reverse("upload_chunk", args=[state["id"], state["files"][0]["id"]]),
            raw,
            content_type="application/octet-stream",
            HTTP_UPLOAD_OFFSET=str(offset),
            HTTP_UPLOAD_CHECKSUM=digest or hashlib.sha256(raw).hexdigest(),
        )

    def ready(self, purpose="photos"):
        state = self.start(purpose).json()
        self.assertEqual(self.send(state).status_code, 200)
        response = self.client.post(reverse("upload_complete", args=[state["id"]]))
        self.assertEqual(response.status_code, 200, response.content)
        return state

    def test_start_paths_fit_postgresql_file_column(self):
        self.client.force_login(self.admin)
        max_length = UploadTransferFile._meta.get_field("content").max_length
        for purpose in ("photos", "logo", "banner", "favicon"):
            with self.subTest(purpose=purpose):
                response = self.start(purpose)
                self.assertEqual(response.status_code, 201, response.content)
                part = UploadTransferFile.objects.get(pk=response.json()["files"][0]["id"])
                self.assertLessEqual(len(part.content.name), max_length)
                self.client.post(reverse("upload_discard", args=[response.json()["id"]]))

    def test_offsets_checksums_duplicate_chunks_and_crash_tail(self):
        self.client.force_login(self.employee)
        state = self.start().json()
        raw = fixtures.PNG_BYTES
        half = len(raw) // 2
        self.assertEqual(self.send(state, raw[:half], digest="wrong").status_code, 409)
        self.assertEqual(self.send(state, raw[:half]).json()["offset"], half)
        self.assertEqual(self.send(state, raw[:half]).json()["offset"], half)
        self.assertEqual(self.send(state, b"bad", offset=1).status_code, 409)
        part = UploadTransferFile.objects.get(pk=state["files"][0]["id"])
        path = Path(part.content.path)
        with path.open("ab") as stream:
            stream.write(b"UNCOMMITTED")
        self.assertEqual(self.send(state, raw[half:], offset=half).status_code, 200)
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(
            self.client.post(reverse("upload_complete", args=[state["id"]])).json()[
                "state"
            ],
            "ready",
        )

    def test_ready_files_reused_after_validation_and_final_save_is_idempotent(self):
        self.client.force_login(self.employee)
        state = self.ready()
        token = state["id"]
        data = self.animal_form_data(
            name="Chunked intake", upload_token=token, vaccination_status=""
        )
        response = self.client.post(reverse("animal_new"), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "You won’t need to upload the same images again.")
        self.assertFalse(Animal.objects.filter(name="Chunked intake").exists())
        data["vaccination_status"] = "Unknown"
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("animal_new"), data)
        self.assertEqual(response.status_code, 302)
        first_url = response.url
        second = self.client.post(reverse("animal_new"), data)
        self.assertEqual(second.url, first_url)
        self.assertEqual(Animal.objects.filter(name="Chunked intake").count(), 1)
        self.assertEqual(
            PhotoUploadBatch.objects.filter(animal__name="Chunked intake").count(), 1
        )
        transfer = UploadTransfer.objects.get(pk=token)
        self.assertEqual(transfer.state, "consumed")
        self.assertFalse(Path(transfer.files.get().content.path).exists())

    def test_editor_retry_returns_receipt_after_save_releases_lease(self):
        self.client.force_login(self.employee)
        state = self.ready()
        url = reverse("animal_edit", args=[self.available.pk])
        data = self.animal_form_data(name="Retried edit", upload_token=state["id"])

        blocked = self.client.post(
            url, data, HTTP_X_PHOTO_FORM="1", HTTP_X_EDIT_LEASE=""
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(UploadTransfer.objects.get(pk=state["id"]).state, "ready")

        first = self.client.post(url, data, HTTP_X_PHOTO_FORM="1")
        self.assertEqual(first.status_code, 200, first.content)
        self.assertIn("redirect_url", first.json())
        retry = self.client.post(
            url, data, HTTP_X_PHOTO_FORM="1", HTTP_X_EDIT_LEASE=""
        )
        self.assertEqual(retry.status_code, 200, retry.content)
        self.assertEqual(retry.json(), first.json())
        self.assertEqual(PhotoUploadBatch.objects.filter(animal=self.available).count(), 1)

        other_form = self.client.post(reverse("animal_new"), data)
        self.assertContains(other_form, "already saved from a different form")
        self.assertEqual(Animal.objects.filter(name="Retried edit").count(), 1)

    def test_volunteer_ready_batch_goes_to_crop_with_suggestions_intact(self):
        self.client.force_login(self.volunteer)
        state = self.ready()
        response = self.client.post(
            reverse("submit_update", args=[self.available.pk]),
            {
                "upload_token": state["id"],
                "energy_level": "High",
                "temperament": ["Friendly"],
            },
        )
        self.assertEqual(response.status_code, 302)
        batch = PhotoUploadBatch.objects.get(user=self.volunteer)
        self.assertEqual(batch.submission_data["energy_level"], "High")
        self.assertEqual(batch.submission_data["temperament"], "Friendly")

    def test_branding_chunk_preview_is_idempotent_and_saves_without_network_reupload(
        self,
    ):
        self.client.force_login(self.admin)
        state = self.ready("logo")
        url = reverse("branding_preview", args=["logo"])
        with self.captureOnCommitCallbacks(execute=True):
            first = self.client.post(url, {"upload_token": state["id"]})
        self.assertEqual(first.status_code, 200, first.content)
        second = self.client.post(url, {"upload_token": state["id"]})
        self.assertEqual(first.json(), second.json())
        self.assertEqual(PendingBrandingUpload.objects.count(), 1)
        self.assertTrue(self.client.get(first.json()["preview_url"]).status_code, 200)

    def test_owner_purpose_and_current_role_are_enforced(self):
        self.client.force_login(self.admin)
        state = self.ready("logo")
        wrong = self.client.post(
            reverse("animal_new"), self.animal_form_data(upload_token=state["id"])
        )
        self.assertEqual(wrong.status_code, 200)
        self.assertContains(wrong, "different image workflow")
        self.client.force_login(self.volunteer)
        self.assertEqual(
            self.client.get(reverse("upload_status", args=[state["id"]])).status_code,
            410,
        )
        self.assertEqual(self.start("banner").status_code, 403)
        self.client.logout()
        self.assertEqual(
            self.client.get(reverse("upload_status", args=[state["id"]])).status_code,
            302,
        )

    def test_start_retries_quota_expiry_and_explicit_discard(self):
        self.client.force_login(self.employee)
        token = uuid.uuid4()
        first = self.start(token=token)
        again = self.start(token=token)
        self.assertEqual(first.json()["id"], again.json()["id"])
        self.assertEqual(UploadTransfer.objects.count(), 1)
        self.start()
        self.start()
        self.assertEqual(self.start().status_code, 400)
        state = first.json()
        self.send(state)
        path = Path(
            UploadTransferFile.objects.get(transfer_id=state["id"]).content.path
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("upload_discard", args=[state["id"]]))
        self.assertFalse(path.exists())
        self.assertEqual(
            self.client.get(reverse("upload_status", args=[state["id"]])).status_code,
            410,
        )
        other = UploadTransfer.objects.first()
        other.expires_at = timezone.now() - timedelta(seconds=1)
        other.save()
        self.assertEqual(
            self.client.get(reverse("upload_status", args=[other.pk])).status_code, 410
        )
        with self.captureOnCommitCallbacks(execute=True):
            call_command("cleanup_photo_batches", verbosity=0)
        self.assertFalse(UploadTransfer.objects.filter(pk=other.pk).exists())

    def test_upload_errors_explain_recovery_without_protocol_details(self):
        self.client.force_login(self.employee)
        malformed = self.client.post(reverse("upload_start"), "{", content_type="application/json")
        self.assertEqual(malformed.status_code, 400)
        self.assertEqual(
            malformed.json()["error"],
            "We couldn’t read the upload request. Select your files again and retry.",
        )
        state = self.start().json()
        corrupt = self.send(state, digest="0" * 64)
        self.assertEqual(corrupt.status_code, 409)
        self.assertEqual(
            corrupt.json()["error"],
            "Part of the upload didn’t arrive intact. Try again with the same files.",
        )
        self.assertEqual(self.send(state).status_code, 200)

    def test_unavailable_upload_shows_discard_recovery_in_both_editors(self):
        token = uuid.uuid4()
        for user, url, data in (
            (self.employee, reverse("animal_new"), {"name": "Keep profile name"}),
            (self.volunteer, reverse("submit_update", args=[self.available.pk]), {"notes": "Keep volunteer note"}),
        ):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.post(url, {**data, "upload_token": str(token)})
                self.assertContains(response, "These temporary images can’t be used.")
                self.assertContains(response, 'class="capacity-note wide staged-upload"')
                self.assertContains(response, 'id="id_photos_error" role="alert" data-photo-field-errors')
                self.assertContains(response, next(iter(data.values())))
                discard = self.client.post(reverse("upload_discard", args=[token]))
                self.assertEqual(discard.status_code, 410)
                self.assertIn("expired or is unavailable", discard.json()["error"])

    def test_incomplete_and_invalid_decoded_files_cannot_be_saved(self):
        self.client.force_login(self.employee)
        state = self.start().json()
        self.assertEqual(
            self.client.post(
                reverse("upload_complete", args=[state["id"]])
            ).status_code,
            400,
        )
        response = self.client.post(
            reverse("animal_new"), self.animal_form_data(upload_token=state["id"])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Wait for all files")
        invalid = self.start(raws=[("broken.png", b"not an image")]).json()
        self.send(invalid, b"not an image")
        self.assertEqual(
            self.client.post(
                reverse("upload_complete", args=[invalid["id"]])
            ).status_code,
            400,
        )
        self.assertEqual(UploadTransfer.objects.get(pk=invalid["id"]).state, "open")

    def test_csrf_required_and_batch_size_limited(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.employee)
        self.assertEqual(
            client.post(
                reverse("upload_start"), data="{}", content_type="application/json"
            ).status_code,
            403,
        )
        self.client.force_login(self.employee)
        self.assertEqual(
            self.start(raws=[("x.png", fixtures.PNG_BYTES)] * 21).status_code, 400
        )

    def test_crop_failure_rolls_back_generated_files_and_keeps_sources_for_retry(self):
        from unittest.mock import patch
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        from shelter.photo_batches import create_photo_batch, finalize_photo_batch
        from shelter.images import store_cropped_photo
        from django.conf import settings

        batch = create_photo_batch(
            user=self.employee,
            animal=self.available,
            workflow="staff",
            uploads=[
                SimpleUploadedFile(
                    f"{i}.png", fixtures.make_png((128 + i, 90), "red"), content_type="image/png"
                )
                for i in range(2)
            ],
        )
        self.client.force_login(self.employee)
        url = reverse("photo_batch_crop", args=[batch.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        baseline = set(Path(settings.MEDIA_ROOT).rglob("*"))
        count = 0

        def failing(*args, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                raise ValidationError("Processing failed")
            return store_cropped_photo(*args, **kwargs)

        photos = list(batch.photos.all())
        crops = [
            {"x": 0.2, "y": 0.1, "width": 0.35, "height": 0.6},
            {"x": 0.05, "y": 0.1, "width": 0.9, "height": 0.75},
        ]
        data = {
            f"crop_{photo.pk}": json.dumps(crop) for photo, crop in zip(photos, crops)
        }
        data[f"orientation_{photos[0].pk}"] = "portrait"
        with patch("shelter.photo_batches.store_cropped_photo", side_effect=failing):
            response = self.client.post(url, data)
        self.assertContains(response, "Processing failed")
        self.assertEqual(
            [json.loads(card["crop"]) for card in response.context["crop_cards"]], crops
        )
        self.assertEqual(
            [card["orientation"] for card in response.context["crop_cards"]],
            ["portrait", "landscape"],
        )
        batch.refresh_from_db()
        self.assertEqual(batch.status, "pending_crop")
        self.assertEqual(batch.photos.count(), 2)
        self.assertTrue(all(Path(p.original.path).exists() for p in batch.photos.all()))
        self.assertFalse(
            [
                p
                for p in Path(settings.MEDIA_ROOT).rglob("*")
                if p.is_file() and p not in baseline
            ]
        )
        finalize_photo_batch(batch.pk, self.employee, {})
        self.assertEqual(self.available.photos.count(), 4)

    def test_cross_batch_file_ids_and_conflicting_manifests_do_not_change_progress(
        self,
    ):
        self.client.force_login(self.employee)
        first = self.start().json()
        second = self.start().json()
        response = self.client.post(
            reverse("upload_chunk", args=[first["id"], second["files"][0]["id"]]),
            fixtures.PNG_BYTES,
            content_type="application/octet-stream",
            HTTP_UPLOAD_OFFSET="0",
            HTTP_UPLOAD_CHECKSUM=hashlib.sha256(fixtures.PNG_BYTES).hexdigest(),
        )
        self.assertEqual(response.status_code, 404)
        conflict = self.start(
            raws=[("different.png", fixtures.PNG_BYTES)], token=first["id"]
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(
            UploadTransferFile.objects.get(transfer_id=first["id"]).received, 0
        )

    def test_temporary_write_failure_can_retry_without_duplicate_bytes(self):
        from unittest.mock import patch

        self.client.force_login(self.employee)
        state = self.start().json()
        with patch("os.fsync", side_effect=OSError("disk unavailable")):
            response = self.send(state)
        self.assertEqual(response.status_code, 507)
        self.assertEqual(
            UploadTransferFile.objects.get(transfer_id=state["id"]).received, 0
        )
        self.assertEqual(self.send(state).status_code, 200)
        part = UploadTransferFile.objects.get(transfer_id=state["id"])
        self.assertEqual(Path(part.content.path).read_bytes(), fixtures.PNG_BYTES)

    def test_ready_chunk_replay_is_safe_and_consumed_upload_rejects_more_data(self):
        self.client.force_login(self.employee)
        state = self.ready()
        self.assertEqual(self.send(state).status_code, 200)
        response = self.client.post(
            reverse("animal_new"),
            self.animal_form_data(name="Receipt test", upload_token=state["id"]),
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.send(state).status_code, 409)

    def test_resumes_partial_upload_after_real_logout_and_sign_in_with_fresh_csrf(self):
        from django.conf import settings
        from django.test import Client

        self.client = EditorClient(enforce_csrf_checks=True)
        login = reverse("login")

        def csrf():
            return self.client.cookies[settings.CSRF_COOKIE_NAME].value

        def sign_in():
            self.client.get(login)
            response = self.client.post(
                login,
                {"email": self.employee.email, "password": "Trail123!"},
                HTTP_X_CSRFTOKEN=csrf(),
            )
            self.assertEqual(response.status_code, 302)

        def send(state, raw, offset):
            return self.client.post(
                reverse("upload_chunk", args=[state["id"], state["files"][0]["id"]]),
                raw,
                content_type="application/octet-stream",
                HTTP_X_CSRFTOKEN=csrf(),
                HTTP_UPLOAD_OFFSET=str(offset),
                HTTP_UPLOAD_CHECKSUM=hashlib.sha256(raw).hexdigest(),
            )

        sign_in()
        original_csrf = csrf()
        raw = fixtures.PNG_BYTES
        start = self.client.post(
            reverse("upload_start"),
            {
                "id": str(uuid.uuid4()),
                "purpose": "photos",
                "files": [{"name": "photo.png", "size": len(raw), "type": "image/png"}],
            },
            content_type="application/json",
            HTTP_X_CSRFTOKEN=original_csrf,
        )
        self.assertEqual(start.status_code, 201)
        state = start.json()
        half = len(raw) // 2
        self.assertEqual(send(state, raw[:half], 0).json()["offset"], half)
        self.client.post(reverse("logout"), HTTP_X_CSRFTOKEN=original_csrf)
        self.assertEqual(
            self.client.get(reverse("upload_status", args=[state["id"]])).status_code,
            302,
        )
        sign_in()
        self.assertNotEqual(csrf(), original_csrf)
        recovered = self.client.get(reverse("upload_status", args=[state["id"]])).json()
        self.assertEqual(recovered["files"][0]["offset"], half)
        self.assertEqual(send(recovered, raw[half:], half).json()["offset"], len(raw))
        self.assertEqual(
            self.client.post(
                reverse("upload_complete", args=[state["id"]]), HTTP_X_CSRFTOKEN=csrf()
            ).json()["state"],
            "ready",
        )
