"""Volunteer field grouping and bounded staff animal lookup."""

from datetime import date
from django.test import TestCase
from django.urls import reverse
from shelter.models import Animal, Submission, SubmissionPhoto
from . import test_django_app as fixtures


class SubmissionUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)
        cls.first = Submission.objects.create(
            animal=cls.available,
            user=cls.volunteer,
            observations="A selectable submission",
        )
        for number in range(25):
            animal = Animal.objects.create(
                animal_id=f"TT-LOOKUP-{number:03}",
                name=f"Lookup Animal {number:03}",
                species="Dog",
                age=2,
                age_unit="Years",
                intake_date=date.today(),
                intake_type="Transfer",
                held_at="Kennel",
                placed_date=date.today(),
            )
            Submission.objects.create(
                animal=animal,
                user=cls.volunteer,
                observations=f"Lookup observation {number}",
            )
        # Duplicate submissions must not duplicate the picker result.
        Submission.objects.create(
            animal=cls.available,
            user=cls.volunteer,
            observations="Second submission",
            status="Accepted",
        )

    def test_volunteer_checkbox_groups_use_fieldsets_and_real_labels(self):
        self.client.force_login(self.volunteer)
        page = self.client.get(reverse("submit_update", args=[self.available.pk]))
        self.assertContains(page, "<legend>Temperament</legend>")
        self.assertContains(page, "<legend>Good with</legend>")
        self.assertContains(
            page, "Select any that apply, or leave this field blank.", count=2
        )
        self.assertNotContains(page, 'value="Unknown"')
        self.assertContains(
            page, "Provide at least one observation, behavior choice, note or photo."
        )
        for field, values in (
            ("temperament", ("Friendly", "Shy", "Anxious", "Aggressive")),
            ("good_with", ("Dogs", "Cats", "Children")),
        ):
            for i, value in enumerate(values):
                self.assertContains(page, f'for="id_{field}_{i}"')
                self.assertContains(page, f'value="{value}"')
        self.assertContains(page, "two-col volunteer-submission-layout")
        self.assertContains(page, "data-photo-editor")
        self.assertContains(page, "data-upload-progress")

    def test_invalid_unknown_keeps_choices_and_separates_help_and_error(self):
        self.client.force_login(self.volunteer)
        page = self.client.post(
            reverse("submit_update", args=[self.available.pk]),
            {
                "observations": "Still here",
                "temperament": ["Friendly", "Unknown"],
                "good_with": ["Cats"],
            },
        )
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="id_temperament-help"')
        self.assertContains(page, 'id="id_temperament-errors" role="alert"')
        self.assertContains(page, "Select a valid choice.")
        self.assertContains(page, 'value="Cats"')
        self.assertEqual(
            Submission.objects.filter(observations="Still here").count(), 0
        )

    def test_lookup_is_staff_only_get_only_and_not_cacheable(self):
        url = reverse("submission_animal_search")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(url).status_code, 403)
        for staff in (self.employee, self.admin):
            self.client.force_login(staff)
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertIn("no-store", page["Cache-Control"])
            self.assertEqual(self.client.post(url).status_code, 405)

    def test_lookup_is_bounded_paginated_stable_and_deduplicated(self):
        self.client.force_login(self.employee)
        url = reverse("submission_animal_search")
        first = self.client.get(url).json()
        second = self.client.get(url, {"page": 2}).json()
        self.assertEqual(first["count"], 26)
        self.assertEqual(len(first["results"]), 20)
        self.assertEqual(len(second["results"]), 6)
        self.assertTrue(first["has_next"])
        self.assertFalse(second["has_next"])
        ids = [a["id"] for a in first["results"] + second["results"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn(str(self.hidden.pk), ids)
        self.assertEqual(first, self.client.get(url).json())

    def test_lookup_matches_names_or_ids_and_handles_no_matches(self):
        self.client.force_login(self.admin)
        url = reverse("submission_animal_search")
        for query in ("animal 012", "TT-LOOKUP-012"):
            result = self.client.get(url, {"q": query}).json()
            self.assertEqual(result["count"], 1)
            self.assertEqual(result["results"][0]["animal_id"], "TT-LOOKUP-012")
        result = self.client.get(url, {"q": "no such animal"}).json()
        self.assertEqual(result["results"], [])
        self.assertEqual(result["start"], 0)
        self.assertFalse(result["has_next"])
        self.assertEqual(self.client.get(url, {"page": "invalid"}).status_code, 200)

    def test_staff_queue_does_not_embed_all_animals_and_preserves_selection(self):
        self.client.force_login(self.employee)
        page = self.client.get(reverse("submissions"), {"animal": self.available.pk})
        self.assertContains(page, "data-search-picker")
        self.assertNotContains(page, '<select name="animal">')
        self.assertContains(page, f'name="animal" value="{self.available.pk}"')
        self.assertContains(
            page, self.available.name + " · " + self.available.animal_id
        )
        self.assertEqual(page.context["counts"]["Pending"], 1)
        self.assertEqual(page.context["counts"]["Accepted"], 1)
        self.assertNotContains(page, "Lookup Animal")
        self.client.force_login(self.volunteer)
        self.assertNotContains(
            self.client.get(reverse("submissions")), "data-search-picker"
        )

    def test_plain_search_without_javascript_filters_queue_and_counts(self):
        self.client.force_login(self.employee)
        for query in ("animal 012", "TT-LOOKUP-012"):
            page = self.client.get(reverse("submissions"), {"animal_query": query})
            self.assertEqual(page.context["counts"]["Pending"], 1)
            self.assertEqual(
                page.context["submissions"][0].animal.animal_id, "TT-LOOKUP-012"
            )
        for invalid in ("-1", "invalid", "9" * 100):
            page = self.client.get(reverse("submissions"), {"animal": invalid})
            self.assertEqual(page.context["counts"]["Pending"], 0)
            self.assertEqual(len(page.context["submissions"]), 0)

    def test_photo_queue_paginates_animal_groups_in_each_status(self):
        animals = Animal.objects.filter(animal_id__startswith="TT-LOOKUP")[:7]
        for animal in animals:
            submission = animal.submissions.first()
            for status in ("Pending", "Approved", "Rejected"):
                SubmissionPhoto.objects.bulk_create(
                    [SubmissionPhoto(submission=submission, status=status) for _ in range(4)]
                )
        self.client.force_login(self.employee)
        for status in ("Pending", "Approved", "Rejected"):
            filters = {"kind": "photos", "status": status}
            first = self.client.get(reverse("submissions"), filters)
            second = self.client.get(reverse("submissions"), {**filters, "page": 2})
            self.assertContains(first, "data-photo-open", count=18)
            self.assertContains(second, "data-photo-open", count=3)
            self.assertEqual(first.context["counts"][status], 28)
            first_ids = {g["animal"].pk for g in first.context["photo_groups"]}
            second_ids = {g["animal"].pk for g in second.context["photo_groups"]}
            self.assertFalse(first_ids & second_ids)
            self.assertContains(first, f"View all 4 {status.lower()} photos", count=6)
            self.assertNotContains(first, "data-select-photo-group")
            detail = self.client.get(
                reverse("submissions"), {**filters, "photo_animal": next(iter(second_ids))}
            )
            self.assertContains(detail, "data-photo-open", count=4)
            self.assertNotContains(detail, f"View all 4 {status.lower()} photos")
            if status == "Pending":
                self.assertContains(detail, "data-select-photo-group")

    def test_animal_lookup_follows_search_permissions_filters_and_breed_values(self):
        url = reverse("animal_search_options")
        self.assertEqual(self.client.get(url, {"q": self.hidden.name}).json()["results"], [])
        self.assertEqual(
            self.client.get(url, {"q": self.available.name}).json()["results"][0]["value"],
            self.available.animal_id,
        )
        self.available.breed = "Terrier Mix"
        self.available.save(update_fields=["breed"])
        matches = self.client.get(url, {"field": "breed", "q": "terrier", "species": "Dog"})
        self.assertEqual(matches.json()["results"], [{"name": "Terrier Mix", "value": "Terrier Mix"}])
        self.assertIn("no-store", matches["Cache-Control"])
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(url, {"q": self.hidden.name}).json()["count"], 1)
        self.hidden.is_archived = True
        self.hidden.save(update_fields=["is_archived"])
        self.assertEqual(self.client.get(url, {"q": self.hidden.name}).json()["count"], 0)
        self.assertEqual(
            self.client.get(url, {"q": self.hidden.name, "include_archived": "1"}).json()["count"],
            1,
        )
        self.client.force_login(self.volunteer)
        params = {"q": self.hidden.name, "status": self.hidden.status, "include_archived": "1"}
        self.assertEqual(self.client.get(url, params).json()["count"], 1)
        self.assertEqual(self.client.get(url, {**params, "status": "Available"}).json()["count"], 0)

    def test_account_lookup_is_admin_only_and_respects_role_and_status(self):
        url = reverse("user_search_options")
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(url, {"q": self.volunteer.email}).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.get(url, {"q": self.volunteer.full_name, "role": "Volunteer"})
        self.assertEqual(response.json()["results"][0]["value"], self.volunteer.email)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.get(url, {"role": "Volunteer", "status": "inactive"}).json()["count"], 0)

    def test_one_valid_field_is_enough_and_all_empty_is_rejected(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.utils.datastructures import MultiValueDict
        from shelter.forms import SubmissionForm

        for data in (
            {"observations": "An observation"},
            {"notes": "A note"},
            {"temperament": ["Friendly"]},
            {"good_with": ["Dogs"]},
        ):
            with self.subTest(data=data):
                form = SubmissionForm(data)
                self.assertTrue(form.is_valid(), form.errors)
        form = SubmissionForm(
            {},
            MultiValueDict(
                {
                    "photos": [
                        SimpleUploadedFile(
                            "photo.png", fixtures.PNG_BYTES, content_type="image/png"
                        )
                    ]
                }
            ),
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(
            SubmissionForm({"observations": "   ", "notes": ""}).is_valid()
        )
        for field in ("observations", "notes", "temperament", "good_with", "photos"):
            self.assertFalse(SubmissionForm().fields[field].required)
