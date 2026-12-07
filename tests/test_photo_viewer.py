from unittest.mock import patch

from django.db.models import QuerySet
from django.test import TestCase
from django.urls import reverse
from shelter.models import Submission, SubmissionPhoto, AnimalPhoto
from . import test_django_app as fixtures


class PhotoViewerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)
        cls.contribution = Submission.objects.create(
            animal=cls.available, user=cls.volunteer, observations="Photos"
        )
        cls.photos = [
            SubmissionPhoto.objects.create(
                submission=cls.contribution, original_filename=f"photo{i}.png"
            )
            for i in range(20)
        ]

    def api(self, **kwargs):
        return self.client.get(reverse("photo_viewer"), kwargs)

    def test_contribution_global_index_includes_removed_photos_across_pages(self):
        self.client.force_login(self.volunteer)
        result = self.api(
            kind="contribution", object=self.contribution.pk, photo=self.photos[14].pk
        ).json()
        self.assertEqual(
            (result["index"], result["total"], result["src"]), (14, 20, "")
        )
        last = self.api(
            kind="contribution", object=self.contribution.pk, index=-1
        ).json()
        self.assertEqual(last["id"], self.photos[-1].pk)
        page = self.client.get(
            reverse("contribution_detail", args=[self.contribution.pk]), {"page": 2}
        )
        self.assertContains(page, "data-photo-open", count=10)
        self.assertContains(page, "Image no longer available")
        self.assertContains(page, "data-upload-photo-viewer")

    def test_my_contributions_displays_preview_slots_without_review_details(self):
        first = self.photos[0]
        first.image = "submissions/web/volunteer.jpg"
        first.status = "Approved"
        first.rejection_reason = "Staff notes stay private"
        first.save()
        self.client.force_login(self.volunteer)
        page = self.client.get(reverse("submissions"))
        self.assertContains(page, "Submitted photos (20)")
        self.assertContains(page, first.url)
        self.assertContains(page, "data-photo-open", count=3)
        self.assertContains(page, "Image no longer available")
        self.assertContains(page, "View all 20 submitted photos")
        self.assertContains(page, 'class="submission-photo contribution-more-photos"')
        self.assertContains(page, reverse("contribution_detail", args=[self.contribution.pk]) + "#submitted-photos")
        self.assertNotContains(page, "Staff notes stay private")
        self.assertNotContains(page, "Download original")

    def test_contribution_views_render_only_submitted_sections_and_fields(self):
        photo_only = Submission.objects.create(animal=self.available, user=self.volunteer)
        SubmissionPhoto.objects.create(submission=photo_only, original_filename="only.jpg")
        text_only = Submission.objects.create(
            animal=self.available, user=self.volunteer, notes="A written note.", observations="   "
        )
        for user in (self.volunteer, self.employee):
            self.client.force_login(user)
            photo_detail = self.client.get(reverse("contribution_detail", args=[photo_only.pk]))
            self.assertContains(photo_detail, "Submitted photos (1)")
            self.assertNotContains(photo_detail, 'class="panel contribution-suggestions"')
            text_detail = self.client.get(reverse("contribution_detail", args=[text_only.pk]))
            self.assertContains(text_detail, "Notes:")
            self.assertContains(text_detail, "A written note.")
            self.assertNotContains(text_detail, "Temperament:")
            self.assertNotContains(text_detail, "Energy level:")
            self.assertNotContains(text_detail, 'id="submitted-photos"')
            queue = self.client.get(reverse("submissions"))
            self.assertContains(queue, "Notes:")
            self.assertNotContains(queue, "Temperament:")
            if user.role == "Volunteer":
                cards = queue.content.decode().split('<article class="submission-card">')
                photo_card = next(card for card in cards if "only.jpg" in card)
                self.assertNotIn('class="submission-body"', photo_card)
                self.assertNotIn("View all", photo_card)

    def test_pending_photo_groups_match_viewer_order(self):
        other_animal = type(self.available).objects.exclude(pk=self.available.pk).first()
        other = Submission.objects.create(animal=other_animal, user=self.volunteer)
        photo = SubmissionPhoto.objects.create(submission=other)
        self.client.force_login(self.employee)
        queue = self.client.get(reverse("submissions"), {"kind": "photos"})
        self.assertContains(queue, f'id="photo-group-{self.available.pk}"')
        self.assertContains(queue, f'data-photo-id="{self.photos[-1].pk}"')
        self.assertContains(queue, "data-select-photo-group")
        self.assertContains(queue, "View all 20 pending photos")
        detail = self.client.get(
            reverse("submissions"), {"kind": "photos", "photo_animal": self.available.pk}
        )
        self.assertContains(detail, "data-photo-open", count=12)
        self.assertContains(detail, "Page 1 of 2")
        self.assertNotContains(detail, f'id="photo-group-{other_animal.pk}"')
        self.assertEqual(
            self.api(kind="review", object=self.available.pk, photo=self.photos[-1].pk)
            .json()["total"],
            20,
        )
        result = self.api(kind="review", photo=photo.pk).json()
        self.assertEqual(result["index"], 0 if other_animal.pk < self.available.pk else 20)
        self.assertEqual(self.api(kind="review", index=result["index"]).json()["id"], photo.pk)

    def test_permissions_for_bank_review_and_other_contribution(self):
        self.client.force_login(self.volunteer)
        for kind in ["bank", "review"]:
            self.assertEqual(
                self.api(kind=kind, object=self.available.pk).status_code, 404
            )
        other = Submission.objects.create(animal=self.available, user=self.employee)
        self.assertEqual(
            self.api(kind="contribution", object=other.pk).status_code, 404
        )
        self.client.logout()
        self.assertEqual(
            self.api(kind="contribution", object=self.contribution.pk).status_code, 302
        )

    def test_bank_order_and_empty_gallery(self):
        self.client.force_login(self.employee)
        last = AnimalPhoto.objects.create(
            animal=self.available,
            external_url="https://example.com/private.jpg",
            position=8,
        )
        value = self.api(kind="bank", object=self.available.pk, photo=last.pk).json()
        self.assertEqual((value["index"], value["total"]), (2, 3))
        self.assertEqual(value["src"], last.url)
        last.delete()
        stale = self.api(kind="bank", object=self.available.pk, photo=last.pk or 999999)
        self.assertEqual(stale.status_code, 404)
        self.assertEqual(stale.json()["total"], 2)
        self.available.photos.all().delete()
        self.assertEqual(
            self.api(kind="bank", object=self.available.pk, index=0).json()["total"], 0
        )

    def test_review_status_filter_and_global_order(self):
        self.client.force_login(self.employee)
        self.photos[0].status = "Rejected"
        self.photos[0].save()
        value = self.api(
            kind="review",
            status="Pending",
            animal=self.available.pk,
            photo=self.photos[-1].pk,
        ).json()
        self.assertEqual((value["index"], value["total"]), (0, 19))
        queue = self.client.get(
            reverse("submissions"), {"kind": "photos", "status": "Pending"}
        )
        self.assertEqual(queue.context["photo_groups"][0]["photos"][0].pk, self.photos[-1].pk)
        self.assertEqual(
            self.api(
                kind="review", status="Rejected", animal=self.available.pk, index=0
            ).json()["total"],
            1,
        )
        self.assertEqual(
            self.api(kind="review", animal="invalid", index=0).json()["total"], 0
        )
        self.assertEqual(self.api(kind="review", index="bad").status_code, 400)

    def test_viewer_reports_new_total_if_bank_photo_disappears_during_read(self):
        self.client.force_login(self.employee)
        last = self.available.photos.order_by("position", "pk").last()
        original_count = QuerySet.count
        removed = False

        def count_then_remove(queryset):
            nonlocal removed
            count = original_count(queryset)
            if queryset.model is AnimalPhoto and not removed:
                removed = True
                last.delete()
            return count

        with patch.object(QuerySet, "count", count_then_remove):
            response = self.api(kind="bank", object=self.available.pk, index=-1)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(self.api(kind="bank", object=self.available.pk, index=0).status_code, 200)
