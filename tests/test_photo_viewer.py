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
        self.assertEqual(queue.context["submissions"][0].pk, self.photos[-1].pk)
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
