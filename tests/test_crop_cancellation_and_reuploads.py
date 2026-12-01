"""Image-only cancellation and isolation of repeated identical uploads."""

import tempfile
from pathlib import Path
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from shelter.images import delete_photo_files, store_cropped_photo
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
class CropCancellationAndReuploadTests(TestCase):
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
        return finalize_photo_batch(batch.pk, batch.user, payload)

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

    def test_crop_help_is_user_facing_and_cancellation_is_explained_near_button(self):
        for user, workflow in ((self.volunteer, "volunteer"), (self.employee, "staff")):
            batch = self.batch(user, workflow)
            self.client.force_login(user)
            page = self.client.get(reverse("photo_batch_crop", args=[batch.pk]))
            self.assertContains(page, "Drag the selection to reposition it")
            self.assertContains(page, "Only these uploaded photos will be discarded.")
            self.assertContains(page, 'aria-describedby="crop-cancel-help"')
            for internal in ("stays fixed", "configured orientation", "letterboxing"):
                self.assertNotContains(page, internal)
            if workflow == "volunteer":
                self.assertContains(page, "Nothing is sent for review when you cancel.")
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

    def test_retained_approved_photo_and_identical_reupload_do_not_overwrite_or_cross_permissions(
        self,
    ):
        _, pk = self.finalize(self.batch())
        submitted = SubmissionPhoto.objects.get(submission_id=pk)
        old_original, old_web = (
            Path(submitted.original_image.path),
            Path(submitted.image.path),
        )
        old_bytes = old_web.read_bytes()
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("review_submission", args=[pk, "approve"]),
            {"approve_photo": [submitted.pk]},
        )
        self.assertEqual(response.status_code, 302)
        official = self.available.photos.get(image=submitted.image.name)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("animal_edit", args=[self.available.pk]),
                self.animal_form_data(remove_photo=[str(official.pk)]),
            )
        self.assertFalse(AnimalPhoto.objects.filter(pk=official.pk).exists())
        self.assertEqual(old_original.read_bytes(), self.raw)
        self.assertEqual(old_web.read_bytes(), old_bytes)
        self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(photos=self.upload()),
        )
        batch = PhotoUploadBatch.objects.get(
            user=self.employee, status=PhotoUploadBatch.Status.PENDING
        )
        self.finalize(batch)
        replacement = self.available.photos.filter(external_url="").get()
        self.assertNotEqual(
            replacement.original_image.name, submitted.original_image.name
        )
        self.assertNotEqual(replacement.image.name, submitted.image.name)
        self.assertEqual(replacement.original_filename, "same photo.png")
        self.assertEqual(Path(replacement.original_image.path).read_bytes(), self.raw)
        with self.captureOnCommitCallbacks(execute=True):
            delete_photo_files(replacement)
            replacement.delete()
        self.assertTrue(old_web.exists())
        self.assertTrue(old_original.exists())
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(submitted.image.url).status_code, 404)
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(submitted.image.url).status_code, 200)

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
            self.client.post(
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
        page = self.client.get(reverse("organization"))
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
