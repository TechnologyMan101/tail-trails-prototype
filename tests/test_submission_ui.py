"""Volunteer field grouping and bounded staff animal lookup."""

from datetime import date
from django.test import TestCase
from django.urls import reverse
from shelter.models import Animal, Submission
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
            status="Approved",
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
        self.assertContains(page, "data-queue-animal-picker")
        self.assertNotContains(page, '<select name="animal">')
        self.assertContains(page, f'name="animal" value="{self.available.pk}"')
        self.assertContains(
            page, self.available.name + " · " + self.available.animal_id
        )
        self.assertEqual(page.context["counts"]["Pending"], 1)
        self.assertEqual(page.context["counts"]["Approved"], 1)
        self.assertNotContains(page, "Lookup Animal")
        self.client.force_login(self.volunteer)
        self.assertNotContains(
            self.client.get(reverse("submissions")), "data-queue-animal-picker"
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
