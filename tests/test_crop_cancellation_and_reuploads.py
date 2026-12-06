"""Image-only cancellation and isolation of repeated identical uploads."""

import hashlib
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from .editor_client import EditorTestCase

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from shelter.images import store_cropped_photo
from shelter.models import (
    AnimalPhoto,
    Organization,
    PendingBrandingUpload,
    PhotoUploadBatch,
    Submission,
    SubmissionPhoto,
    User,
)
from shelter.photo_batches import create_photo_batch, finalize_photo_batch
from . import test_django_app as fixtures


@override_settings(
    MEDIA_ROOT=tempfile.mkdtemp(),
    PHOTO_WEB_SIZE=(120, 90),
    BRANDING_LOGO_SIZE=64,
    BRANDING_BANNER_SIZE=(180, 60),
)

class CropCancellationAndReuploadTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)
        cls.other = User.objects.create_user(
            username="another@example.test",
            email="another@example.test",
            full_name="Another Volunteer",
            phone="6195550123",
            password="Trail123!",
            role="Volunteer",
        )
        cls.raw = fixtures.make_png((160, 120), "purple")

    animal_form_data = fixtures.TailTrailsTests.animal_form_data

    def upload(self):
        return SimpleUploadedFile("same photo.png", self.raw, content_type="image/png")

    def batch(self, user=None, workflow="volunteer", count=1, data=None):
        return create_photo_batch(
            user=user or self.volunteer,
            animal=self.available,
            workflow=workflow,
            uploads=[self.upload() for _ in range(count)],
            form_data=data or {"observations": "Same image test"},
        )

    def finalize(self, batch):
        payload = {
            str(photo.pk): {"crop": {}, "orientation": "landscape"}
            for photo in batch.photos.all()
        }
        return finalize_photo_batch(batch.pk, batch.user, payload)[:2]

    def stage_brand(self, kind="logo"):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("branding_preview", args=[kind]), {"image": self.upload()}
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["pending_token"]

    def save_brand(self, token):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("organization"),
                {
                    "name": "Branding",
                    "primary_color": "#245C4A",
                    "secondary_color": "#D47A45",
                    "logo_pending_token": token,
                },
            )
        self.assertEqual(response.status_code, 302)
        return Organization.current()

    def test_pending_photo_preview_handles_missing_file_and_expiry(self):
        self.client.force_login(self.volunteer)
        batch = self.batch(count=2)
        photo, expired_photo = batch.photos.all()
        preview_url = reverse("photo_batch_preview", args=[batch.pk, photo.pk])
        response = self.client.get(preview_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])

        photo.original.storage.delete(photo.original.name)
        self.assertEqual(self.client.get(preview_url).status_code, 404)
        batch.expires_at = timezone.now() - timedelta(seconds=1)
        batch.save(update_fields=["expires_at"])
        expired_url = reverse("photo_batch_preview", args=[batch.pk, expired_photo.pk])
        self.assertEqual(self.client.get(expired_url).status_code, 404)

    def test_expired_crops_are_not_offered_for_resuming_in_either_editor(self):
        for user, workflow, route in (
            (self.employee, "staff", "animal_edit"),
            (self.volunteer, "volunteer", "submit_update"),
        ):
            with self.subTest(workflow=workflow):
                batch = self.batch(user, workflow)
                self.client.force_login(user)
                editor = reverse(route, args=[self.available.pk])
                crop = reverse("photo_batch_crop", args=[batch.pk])
                self.assertContains(self.client.get(editor), f'href="{crop}"')
                batch.expires_at = timezone.now() - timedelta(seconds=1)
                batch.save(update_fields=["expires_at"])
                self.assertNotContains(self.client.get(editor), f'href="{crop}"')

    def test_branding_preview_handles_missing_original(self):
        org = self.save_brand(self.stage_brand())
        url = reverse("branding_preview", args=["logo"])
        self.assertEqual(self.client.get(url).status_code, 200)
        org.logo_original.storage.delete(org.logo_original.name)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertContains(self.client.get(reverse("organization")), "Original unavailable")

    def test_staff_can_save_crops_and_return_to_the_photo_bank(self):
        self.client.force_login(self.employee)
        batch = self.batch(self.employee, "staff")
        url = reverse("photo_batch_crop", args=[batch.pk])
        page = self.client.get(url)
        self.assertContains(page, "Save crops and choose public photos")
        self.assertContains(page, "Save crops and view profile")
        editor = reverse("animal_edit", args=[self.available.pk])
        response = self.client.post(url, {"after_save": "photo_bank"})
        self.assertEqual(response["Location"], editor + "#photo-bank")
        self.assertContains(self.client.get(editor), 'id="photo-bank"')
        photo = self.available.photos.exclude(external_url__gt="").get()
        self.assertFalse(photo.is_published)
        self.assertEqual(self.client.post(url, {"after_save": "photo_bank"})["Location"], editor + "#photo-bank")
        self.assertEqual(self.available.photos.filter(pk=photo.pk).count(), 1)
        self.assertEqual(self.client.post(url, {"after_save": "profile"})["Location"], reverse("animal_profile", args=[self.available.pk]))

    def test_crop_help_is_user_facing_and_cancellation_is_explained_near_button(self):
        for user, workflow in ((self.volunteer, "volunteer"), (self.employee, "staff")):
            batch = self.batch(user, workflow)
            self.client.force_login(user)
            page = self.client.get(reverse("photo_batch_crop", args=[batch.pk]))
            self.assertContains(page, "Drag the selection to reposition it")
            self.assertContains(page, '<div class="crop-loading" data-crop-loading aria-hidden="true">', count=1)
            self.assertContains(page, "Only these uploaded photos will be discarded.")
            self.assertContains(page, 'aria-describedby="crop-cancel-help"')
            for internal in ("stays fixed", "configured orientation", "letterboxing"):
                self.assertNotContains(page, internal)
            if workflow == "volunteer":
                self.assertContains(page, "Nothing is sent for review when you cancel.")
                self.assertNotContains(page, "Save crops and choose public photos")
            else:
                self.assertContains(
                    page,
                    "The saved animal profile and its existing photos will be kept.",
                )
        self.client.force_login(self.admin)
        branding = self.client.get(reverse("organization"))
        self.assertNotContains(branding, "image remains fixed")
        self.assertNotContains(branding, "configured ratio")
        self.assertContains(branding, "Only unsaved image changes are discarded.")
        self.assertContains(branding, "Cancel changes discards all unsaved settings")

    def test_volunteer_cancellation_preserves_text_and_checkbox_values_without_submitting(
        self,
    ):
        self.client.force_login(self.volunteer)
        data = {
            "observations": "Keep my observation",
            "temperament": ["Friendly", "Shy"],
            "good_with": ["Cats", "Children"],
            "notes": "Keep my note",
            "energy_level": "High",
            "photos": self.upload(),
        }
        self.client.post(reverse("submit_update", args=[self.available.pk]), data)
        batch = PhotoUploadBatch.objects.get(user=self.volunteer)
        pending = Path(batch.photos.get().original.path)
        crop = self.client.get(reverse("photo_batch_crop", args=[batch.pk]))
        self.assertContains(crop, "your written update is returned to the form")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("photo_batch_cancel", args=[batch.pk]))
        self.assertFalse(pending.exists())
        self.assertFalse(
            Submission.objects.filter(observations="Keep my observation").exists()
        )
        page = self.client.get(reverse("submit_update", args=[self.available.pk]))
        self.assertEqual(
            page.context["form"]["observations"].value(), "Keep my observation"
        )
        self.assertEqual(page.context["form"]["notes"].value(), "Keep my note")
        self.assertEqual(page.context["form"]["energy_level"].value(), "High")
        self.assertEqual(
            page.context["form"]["temperament"].value(), ["Friendly", "Shy"]
        )
        self.assertEqual(
            page.context["form"]["good_with"].value(), ["Cats", "Children"]
        )
        self.client.post(
            reverse("submit_update", args=[self.available.pk]),
            {k: v for k, v in data.items() if k != "photos"},
        )
        self.assertEqual(
            Submission.objects.filter(observations="Keep my observation").count(), 1
        )

    def test_energy_survives_photo_upload_and_crop_submission(self):
        self.client.force_login(self.volunteer)
        self.client.post(
            reverse("submit_update", args=[self.available.pk]),
            {"energy_level": "Low", "photos": self.upload()},
        )
        batch = PhotoUploadBatch.objects.get(user=self.volunteer)
        self.assertEqual(batch.submission_data["energy_level"], "Low")
        kind, pk = self.finalize(batch)
        self.assertEqual(kind, "submission")
        self.assertEqual(Submission.objects.get(pk=pk).energy_level, "Low")
        self.available.refresh_from_db()
        self.assertEqual(self.available.energy_level, "")

    def test_cancelling_completed_batch_does_not_restore_or_duplicate_submission(self):
        batch = self.batch()
        self.finalize(batch)
        before = Submission.objects.count()
        self.client.force_login(self.volunteer)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("photo_batch_cancel", args=[batch.pk]))
        self.assertRedirects(response, reverse("submissions"))
        self.assertNotIn("volunteer_submission_draft", self.client.session)
        self.assertEqual(Submission.objects.count(), before)

    def test_duplicate_pending_photos_are_isolated_across_users_and_workflows(self):
        first = self.batch(count=2)
        second = self.batch(self.other)
        third = self.batch(self.employee, "staff")
        files = [
            Path(photo.original.path)
            for batch in (first, second, third)
            for photo in batch.photos.all()
        ]
        self.assertEqual(len(files), len(set(files)))
        self.assertTrue(all(file.read_bytes() == self.raw for file in files))
        self.client.force_login(self.volunteer)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("photo_batch_cancel", args=[first.pk]))
        self.assertTrue(all(not file.exists() for file in files[:2]))
        self.assertTrue(all(file.read_bytes() == self.raw for file in files[2:]))
        _, sub_id = self.finalize(second)
        photo = SubmissionPhoto.objects.get(submission_id=sub_id)
        self.assertEqual(Path(photo.original_image.path).read_bytes(), self.raw)
        self.finalize(third)
        official = self.available.photos.exclude(external_url__gt="").get()
        self.assertNotEqual(photo.original_image.name, official.original_image.name)
        self.assertEqual(Path(official.original_image.path).read_bytes(), self.raw)

    def test_checksum_preflight_is_scoped_to_visible_originals_and_the_contributor(self):
        bank = store_cropped_photo(
            AnimalPhoto(animal=self.available, position=2), self.raw, "private.png"
        )
        own_raw = fixtures.make_png((132, 91), "green")
        submission = Submission.objects.create(animal=self.available, user=self.other)
        store_cropped_photo(SubmissionPhoto(submission=submission), own_raw, "own.png")
        endpoint = reverse("photo_duplicates", args=[self.available.pk])
        entries = [
            {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            for raw in (self.raw, own_raw)
        ]

        def check(**overrides):
            return self.client.post(
                endpoint, json.dumps({"files": entries, **overrides}),
                content_type="application/json",
            )

        self.client.force_login(self.employee)
        self.assertEqual(check().json(), {"duplicates": [0]})
        self.assertEqual(check(exclude_bank=[bank.pk]).json(), {"duplicates": []})
        self.client.force_login(self.other)
        self.assertEqual(check().json(), {"duplicates": [1]})
        self.client.force_login(self.volunteer)
        self.assertEqual(check().json(), {"duplicates": []})
        bank.is_published = True
        bank.save(update_fields=["is_published"])
        self.assertEqual(check(exclude_bank=[bank.pk]).json(), {"duplicates": [0]})
        self.assertEqual(check(files=[{"size": 1, "sha256": "bad"}]).status_code, 400)

    def test_preflight_only_form_keeps_noop_and_allows_other_changes(self):
        self.client.force_login(self.employee)
        url = reverse("animal_edit", args=[self.available.pk])
        data = self.animal_form_data()
        self.client.post(url, data)
        self.available.refresh_from_db()
        original_time = self.available.updated_at
        response = self.client.post(url, {**data, "photo_duplicates_skipped": "1"}, follow=True)
        self.assertContains(response, "Ignored 1 duplicate photo. No changes were saved.")
        self.available.refresh_from_db()
        self.assertEqual(self.available.updated_at, original_time)

        self.client.force_login(self.volunteer)
        url = reverse("submit_update", args=[self.available.pk])
        count = Submission.objects.count()
        response = self.client.post(url, {"photo_duplicates_skipped": "2"}, follow=True)
        self.assertContains(response, "No update was submitted.")
        self.assertEqual(Submission.objects.count(), count)
        self.client.post(url, {"photo_duplicates_skipped": "2", "notes": "Keep this."})
        self.assertEqual(Submission.objects.count(), count + 1)

    def test_existing_bank_duplicate_does_not_save_unchanged_profile(self):
        self.client.force_login(self.employee)
        url = reverse("animal_edit", args=[self.available.pk])
        data = self.animal_form_data()
        self.client.post(url, data)
        self.available.refresh_from_db()
        originally_updated = self.available.updated_at
        store_cropped_photo(AnimalPhoto(animal=self.available, position=2), self.raw, "bank.png")
        response = self.client.post(url, {**data, "photos": self.upload()}, follow=True)
        self.assertContains(response, "Ignored 1 duplicate photo. No changes were saved.")
        self.available.refresh_from_db()
        self.assertEqual(self.available.updated_at, originally_updated)
        self.assertFalse(PhotoUploadBatch.objects.exists())
        response = self.client.post(url, {**data, "photos": self.upload(), "name": "Edited Milo"}, follow=True)
        self.assertContains(response, "Ignored 1 duplicate photo.")
        self.available.refresh_from_db()
        self.assertEqual(self.available.name, "Edited Milo")
        self.assertFalse(PhotoUploadBatch.objects.exists())

    def test_volunteer_duplicate_only_does_not_submit_and_mixed_upload_keeps_new_photo(self):
        self.client.force_login(self.volunteer)
        self.finalize(self.batch())
        url = reverse("submit_update", args=[self.available.pk])
        count = Submission.objects.count()
        response = self.client.post(url, {"photos": self.upload()}, follow=True)
        self.assertContains(response, "Ignored 1 duplicate photo.")
        self.assertContains(response, "No update was submitted.")
        self.assertEqual(Submission.objects.count(), count)
        fresh = fixtures.make_png((100, 90), "green")
        response = self.client.post(url, {
            "photos": [self.upload(), SimpleUploadedFile("new.png", fresh, content_type="image/png")],
            "notes": "Keep these notes.",
        }, follow=True)
        self.assertContains(response, "Ignored 1 duplicate photo.")
        self.assertEqual(response.context["batch"].photos.count(), 1)
        self.assertEqual(Submission.objects.count(), count)
        _, pk = self.finalize(response.context["batch"])
        self.assertEqual(Submission.objects.get(pk=pk).notes, "Keep these notes.")

    def test_deleted_contribution_and_identical_reupload_are_independent(self):
        _, pk = self.finalize(self.batch())
        submitted = SubmissionPhoto.objects.get(submission_id=pk)
        old_original, old_web = (
            Path(submitted.original_image.path),
            Path(submitted.image.path),
        )
        self.client.force_login(self.employee)
        self.client.post(
            reverse("review_photos"), {"action": "approve", "photo": [submitted.pk]}
        )
        official = self.available.photos.get(source_photo=submitted)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("animal_edit", args=[self.available.pk]),
                self.animal_form_data(remove_photo=[official.pk]),
            )
        self.assertFalse(old_web.exists())
        self.assertFalse(old_original.exists())
        _, new_pk = self.finalize(self.batch(self.other))
        replacement = SubmissionPhoto.objects.get(submission_id=new_pk)
        self.assertEqual(Path(replacement.original_image.path).read_bytes(), self.raw)
        self.assertNotEqual(str(old_original), replacement.original_image.path)
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(replacement.image.url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(replacement.image.url).status_code, 200)

    def test_reupload_as_branding_and_other_contribution_remains_independent(self):
        _, sub_id = self.finalize(self.batch())
        photo = SubmissionPhoto.objects.get(submission_id=sub_id)
        _, second_id = self.finalize(self.batch(self.other))
        second = SubmissionPhoto.objects.get(submission_id=second_id)
        official = store_cropped_photo(
            AnimalPhoto(animal=self.available, position=2), self.raw, "same photo.png"
        )
        first_org = self.save_brand(self.stage_brand())
        previous_brand = Path(first_org.logo_original.path)
        second_org = self.save_brand(self.stage_brand())
        self.assertNotEqual(str(previous_brand), second_org.logo_original.path)
        self.assertFalse(previous_brand.exists())
        originals = [
            Path(photo.original_image.path),
            Path(second.original_image.path),
            Path(official.original_image.path),
            Path(second_org.logo_original.path),
        ]
        self.assertEqual(len(originals), len(set(originals)))
        self.assertTrue(all(path.read_bytes() == self.raw for path in originals))
        token = self.stage_brand("banner")
        pending = PendingBrandingUpload.objects.get(pk=token)
        path = Path(pending.original.path)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("branding_preview", args=["banner"]), {"action": "discard"}
            )
        self.assertFalse(path.exists())
        self.assertTrue(all(path.read_bytes() == self.raw for path in originals))

    def test_branding_image_discard_keeps_unsaved_fields_and_saved_images(self):
        org = self.save_brand(self.stage_brand())
        saved = (org.name, org.primary_color, org.secondary_color, org.logo.name)
        self.stage_brand()
        with self.captureOnCommitCallbacks(execute=True):
            discard = self.client.post(
                reverse("branding_preview", args=["logo"]),
                {
                    "action": "discard",
                    "preserve_fields": "1",
                    "name": "Unsaved name",
                    "primary_color": "#112233",
                    "secondary_color": "#445566",
                },
            )
        self.assertFalse(PendingBrandingUpload.objects.exists())
        untouched = self.client.get(reverse("organization"))
        self.assertEqual(untouched.context["form"]["name"].value(), saved[0])
        page = self.client.get(discard.json()["redirect_url"])
        for key, value in {
            "name": "Unsaved name",
            "primary_color": "#112233",
            "secondary_color": "#445566",
        }.items():
            self.assertEqual(page.context["form"][key].value(), value)
        org.refresh_from_db()
        self.assertEqual(
            (org.name, org.primary_color, org.secondary_color, org.logo.name), saved
        )
        self.assertTrue(Path(org.logo.path).exists())
        # General cancel deliberately discards all unsaved fields instead.
        self.client.post(
            reverse("branding_preview", args=["logo"]),
            {"action": "discard", "preserve_fields": "1", "name": "Discard all"},
        )
        self.client.post(
            reverse("branding_preview", args=["logo"]), {"action": "discard"}
        )
        page = self.client.get(reverse("organization"))
        self.assertEqual(page.context["form"]["name"].value(), saved[0])

    def test_same_file_can_be_reuploaded_for_every_branding_asset_by_another_admin(
        self,
    ):
        self.other.role = "Administrator"
        self.other.save(update_fields=["role"])
        original_paths = []
        for user in (self.admin, self.other):
            self.client.force_login(user)
            data = {
                "name": "Same assets",
                "primary_color": "#245C4A",
                "secondary_color": "#D47A45",
            }
            for kind in ("logo", "banner", "favicon"):
                response = self.client.post(
                    reverse("branding_preview", args=[kind]), {"image": self.upload()}
                )
                self.assertEqual(response.status_code, 200)
                data[kind + "_pending_token"] = response.json()["pending_token"]
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse("organization"), data)
            self.assertEqual(response.status_code, 302)
            org = Organization.current()
            paths = [
                Path(getattr(org, kind + "_original").path)
                for kind in ("logo", "banner", "favicon")
            ]
            self.assertEqual(len(set(paths)), 3)
            self.assertTrue(all(path.read_bytes() == self.raw for path in paths))
            self.assertFalse(set(paths).intersection(original_paths))
            original_paths.extend(paths)
