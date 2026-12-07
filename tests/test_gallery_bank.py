"""Separate bank/publication and independent suggestion/photo review boundaries."""

import tempfile
from pathlib import Path
from .editor_client import EditorTestCase

from django.test import override_settings
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from shelter.models import (
    AnimalPhoto,
    Submission,
    SubmissionPhoto,
    AnimalChange,
    PhotoUploadBatch,
)
from shelter.images import store_cropped_photo
from shelter.photo_batches import finalize_photo_batch, create_photo_batch
from . import test_django_app as fixtures


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(), PHOTO_WEB_SIZE=(120, 90))

class GalleryBankTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    animal_form_data = fixtures.TailTrailsTests.animal_form_data

    def candidate(self, **kwargs):
        sub = Submission.objects.create(
            animal=self.available, user=self.volunteer, **kwargs
        )
        return store_cropped_photo(
            SubmissionPhoto(submission=sub), fixtures.PNG_BYTES, "candidate.png"
        )

    def test_suggestions_and_photos_are_independent_and_never_auto_publish(self):
        photo = self.candidate(
            observations="Consider this note", temperament="Shy", energy_level="High"
        )
        self.client.force_login(self.employee)
        before = self.available.behavior_notes
        self.client.post(
            reverse("animal_edit_suggestion", args=[photo.submission.animal_id, photo.submission_id]),
            fixtures.TailTrailsTests.animal_form_data(self, behavior_notes=before),
        )
        photo.refresh_from_db()
        self.available.refresh_from_db()
        self.assertEqual(photo.submission.status, "Accepted")
        self.assertEqual(photo.status, "Pending")
        self.assertEqual(self.available.behavior_notes, before)
        self.client.post(
            reverse("review_photos"), {"photo": [photo.pk], "action": "approve"}
        )
        bank = AnimalPhoto.objects.get(source_photo=photo)
        self.assertFalse(bank.is_published)
        self.client.logout()
        self.assertNotContains(
            self.client.get(reverse("animal_profile", args=[self.available.pk])),
            photo.image.url,
        )
        self.assertEqual(self.client.get(photo.image.url).status_code, 404)
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(photo.image.url).status_code, 200)
        self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(publish_photo=[bank.pk], primary_photo=bank.pk),
        )
        self.client.logout()
        self.assertEqual(self.client.get(photo.image.url).status_code, 200)
        self.assertContains(
            self.client.get(reverse("animal_profile", args=[self.available.pk])),
            photo.image.url,
        )
        self.client.force_login(self.employee)
        self.client.post(
            reverse("animal_edit", args=[self.available.pk]), self.animal_form_data()
        )
        self.client.logout()
        self.assertEqual(self.client.get(photo.image.url).status_code, 404)

    def test_publication_limit_cover_and_foreign_ids_are_validated_atomically(self):
        for n in range(5):
            AnimalPhoto.objects.create(
                animal=self.available, external_url=f"https://example.com/bank{n}.jpg"
            )
        ids = list(self.available.photos.values_list("pk", flat=True))
        self.client.force_login(self.employee)
        url = reverse("animal_edit", args=[self.available.pk])
        for data in [
            self.animal_form_data(publish_photo=ids[:6]),
            self.animal_form_data(publish_photo=ids[:2], primary_photo=ids[-1]),
            self.animal_form_data(publish_photo=[999999]),
            self.animal_form_data(publish_photo=[ids[0], "²"]),
            self.animal_form_data(publish_photo=ids[:2], primary_photo="9" * 20),
            self.animal_form_data(publish_photo=ids[:2], remove_photo=[""]),
        ]:
            page = self.client.post(url, data)
            self.assertEqual(page.status_code, 200)
            self.assertTrue(page.context["form"].errors)
        self.assertEqual(self.available.published_photos.count(), 2)
        self.client.post(
            url, self.animal_form_data(publish_photo=ids[:5], primary_photo=ids[4])
        )
        self.assertEqual(self.available.published_photos.count(), 5)
        self.assertEqual(self.available.primary_photo.pk, ids[4])
        profile = self.client.get(reverse("animal_profile", args=[self.available.pk]))
        cover = self.available.photos.get(pk=ids[4])
        self.assertEqual(profile.context["profile_photos"][0], cover)
        self.assertContains(profile, f'data-gallery-main src="{cover.url}"')
        self.assertContains(profile, 'data-gallery-position>1</span> / 5 photos')

    def test_malformed_photo_review_selection_leaves_candidates_pending(self):
        candidate = self.candidate()
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("review_photos"),
            {"action": "reject", "photo": [candidate.pk, "²", "9" * 20]},
            follow=True,
        )
        self.assertContains(response, "Select between one and 20 pending photos.")
        candidate.refresh_from_db()
        self.assertEqual(candidate.status, "Pending")
        self.assertTrue(candidate.original_image)

    def test_accepting_suggestion_with_only_duplicate_photos_still_archives_it(self):
        suggestion = Submission.objects.create(
            animal=self.available, user=self.volunteer, observations="Consider this note"
        )
        data = self.animal_form_data()
        for field in (
            "vaccination_status", "heartworm_status", "fleas_status", "house_trained", "leash_skills"
        ):
            setattr(self.available, field, data[field])
        self.available.save()
        self.client.force_login(self.employee)
        published_ids = list(self.available.published_photos.values_list("pk", flat=True))
        self.client.post(
            reverse("animal_edit_suggestion", args=[self.available.pk, suggestion.pk]),
            self.animal_form_data(
                publish_photo=published_ids, primary_photo=published_ids[0],
                photo_duplicates_skipped="1",
            ),
        )
        suggestion.refresh_from_db()
        self.assertEqual(suggestion.status, "Accepted")
        self.assertEqual(self.available.photos.count(), len(published_ids))

    def test_rejection_deletes_files_but_keeps_readable_metadata(self):
        photo = self.candidate(observations="Written suggestion")
        files = [Path(photo.image.path), Path(photo.original_image.path)]
        self.client.force_login(self.employee)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("review_photos"),
                {"photo": [photo.pk], "action": "reject", "reason": "STAFF-REASON"},
            )
        photo.refresh_from_db()
        photo.submission.refresh_from_db()
        self.assertEqual(photo.status, "Rejected")
        self.assertEqual(photo.submission.status, "Pending")
        self.assertTrue(all(not p.exists() for p in files))
        self.client.force_login(self.volunteer)
        page = self.client.get(
            reverse("contribution_detail", args=[photo.submission_id])
        )
        self.assertContains(page, "Image no longer available")
        self.assertNotContains(page, "STAFF-REASON")
        self.assertNotContains(page, "Rejected")

    def test_twenty_uploads_remain_unpublished_and_stale_bank_finalization_fails(self):
        self.available.photos.all().delete()
        batch = create_photo_batch(
            user=self.employee,
            animal=self.available,
            workflow="staff",
            uploads=[
                SimpleUploadedFile(
                    f"{i}.png", fixtures.make_png((128 + i, 90), "red"), content_type="image/png"
                )
                for i in range(20)
            ],
        )
        finalize_photo_batch(batch.pk, self.employee, {})
        self.assertEqual(self.available.photos.count(), 20)
        self.assertEqual(self.available.published_photos.count(), 0)
        other = create_photo_batch(
            user=self.employee,
            animal=self.available,
            workflow="staff",
            uploads=[
                SimpleUploadedFile(
                    "overflow.png", fixtures.PNG_BYTES, content_type="image/png"
                )
            ],
        )
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            finalize_photo_batch(other.pk, self.employee, {})
        other.refresh_from_db()
        self.assertEqual(other.status, PhotoUploadBatch.Status.PENDING)

    def test_repeated_review_cannot_duplicate_or_delete_approved_bank_photo(self):
        photo = self.candidate()
        self.client.force_login(self.employee)
        url = reverse("review_photos")
        self.client.post(url, {"photo": [photo.pk], "action": "approve"})
        self.client.post(url, {"photo": [photo.pk], "action": "approve"})
        self.client.post(url, {"photo": [photo.pk], "action": "reject"})
        self.assertEqual(AnimalPhoto.objects.filter(source_photo=photo).count(), 1)
        photo.refresh_from_db()
        self.assertTrue(Path(photo.image.path).exists())

    def test_bank_review_refuses_an_existing_original_and_groups_review_history(self):
        candidate = self.candidate()
        store_cropped_photo(
            AnimalPhoto(animal=self.available), fixtures.PNG_BYTES, "different-name.png"
        )
        self.client.force_login(self.employee)
        url = reverse("review_photos")
        response = self.client.post(
            url, {"photo": [candidate.pk], "action": "approve"}, follow=True
        )
        self.assertContains(response, "matches a photo already in the bank")
        candidate.refresh_from_db()
        self.assertEqual(candidate.status, "Pending")
        pending = self.client.get(reverse("submissions"), {"kind": "photos"})
        self.assertContains(pending, "Download original")
        approved = self.candidate()
        approved.status = "Approved"
        approved.save(update_fields=["status"])
        self.client.post(url, {"photo": [candidate.pk], "action": "reject"})
        for status in ("Approved", "Rejected"):
            queue = self.client.get(
                reverse("submissions"), {"kind": "photos", "status": status}
            )
            self.assertContains(queue, f'id="photo-group-{self.available.pk}"')
            self.assertNotContains(queue, "data-select-photo-group")
            if status == "Rejected":
                self.assertContains(queue, "Original unavailable")

    def test_volunteers_cannot_review_or_read_other_contributions(self):
        photo = self.candidate()
        self.client.force_login(self.volunteer)
        self.assertEqual(
            self.client.post(
                reverse("review_photos"), {"photo": [photo.pk], "action": "approve"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("animal_edit_suggestion", args=[photo.submission.animal_id, photo.submission_id])
            ).status_code,
            403,
        )
        self.client.force_login(self.employee)
        private = Submission.objects.create(
            animal=self.available, user=self.employee, observations="private"
        )
        self.client.force_login(self.volunteer)
        self.assertEqual(
            self.client.get(
                reverse("contribution_detail", args=[private.pk])
            ).status_code,
            404,
        )

    def test_single_page_history_shows_count_without_navigation(self):
        self.client.force_login(self.employee)
        url = reverse("animal_history", args=[self.available.pk])
        for count in (0, 1, 2):
            with self.subTest(count=count):
                if count:
                    AnimalChange.objects.create(
                        animal=self.available, actor=self.employee, action="Profile updated"
                    )
                page = self.client.get(url)
                label = "entry" if count == 1 else "entries"
                self.assertContains(page, f"{count} history {label}")
                self.assertNotContains(page, 'aria-label="Result pages"')

    def test_history_is_readable_and_bounded_and_queue_pages_are_bounded(self):
        for n in range(25):
            AnimalChange.objects.create(
                animal=self.available,
                actor=self.employee,
                action=f"Change {n}",
                details=[{"field": "Name", "before": "old", "after": "new"}],
            )
            Submission.objects.create(
                animal=self.available,
                user=self.volunteer,
                observations=f"Suggestion {n}",
            )
        self.client.force_login(self.employee)
        page = self.client.get(reverse("animal_history", args=[self.available.pk]))
        self.assertEqual(len(page.context["page_obj"]), 10)
        self.assertContains(page, "Previous value")
        self.assertContains(page, "Saved value")
        self.assertContains(page, "Page 1 of 3")
        self.assertEqual(
            len(self.client.get(reverse("submissions")).context["page_obj"]), 10
        )
        self.assertEqual(
            self.client.post(
                reverse("animal_history", args=[self.available.pk])
            ).status_code,
            405,
        )

    @override_settings(MAX_REQUEST_SIZE_MB=1)
    def test_declared_oversized_request_is_rejected(self):
        self.client.force_login(self.employee)
        page = self.client.generic(
            "POST",
            reverse("animal_edit", args=[self.available.pk]),
            b"",
            CONTENT_LENGTH=str(2 * 1024 * 1024),
        )
        self.assertEqual(page.status_code, 413)
