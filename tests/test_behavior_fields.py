"""Behavior input, optional choices, private editor fields and medical schema."""


from .editor_client import EditorTestCase

from django.urls import reverse
from shelter.forms import AnimalForm, SubmissionForm
from shelter.models import Animal, Submission
from . import test_django_app as fixtures



class BehaviorFieldTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    animal_form_data = fixtures.TailTrailsTests.animal_form_data

    def test_editor_choices_save_multiple_and_empty_as_unknown(self):
        data = self.animal_form_data(
            temperament=["Friendly", "Anxious"],
            good_with=["Dogs", "Children"],
            energy_level="High",
        )
        form = AnimalForm(data, instance=self.available, user=self.employee)
        self.assertTrue(form.is_valid(), form.errors)
        animal = form.save()
        self.assertEqual(animal.temperament, "Friendly, Anxious")
        self.assertEqual(animal.good_with, "Dogs, Children")
        self.assertEqual(animal.energy_level, "High")
        loaded = AnimalForm(instance=animal)
        self.assertEqual(loaded["temperament"].value(), ["Friendly", "Anxious"])
        form = AnimalForm(
            self.animal_form_data(temperament=[], good_with=[], energy_level=""),
            instance=animal,
            user=self.employee,
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        page = self.client.get(reverse("animal_profile", args=[animal.pk]))
        self.assertContains(page, "<dt>Temperament</dt><dd>Unknown</dd>", html=True)
        self.assertContains(page, "<dt>Good with</dt><dd>Unknown</dd>", html=True)

    def test_invalid_behavior_values_rejected(self):
        for field, value in [
            ("temperament", ["Custom"]),
            ("good_with", ["Unknown"]),
            ("energy_level", "Extreme"),
        ]:
            form = AnimalForm(
                self.animal_form_data(**{field: value}), instance=self.available
            )
            self.assertFalse(form.is_valid())
            self.assertIn(field, form.errors)

    def test_energy_only_volunteer_submission_and_private_list(self):
        form = SubmissionForm({"energy_level": "Medium"})
        self.assertTrue(form.is_valid(), form.errors)
        self.client.force_login(self.volunteer)
        response = self.client.post(
            reverse("submit_update", args=[self.available.pk]),
            {"energy_level": "Medium"},
        )
        self.assertEqual(response.status_code, 302)
        submission = Submission.objects.get(user=self.volunteer, energy_level="Medium")
        self.assertEqual(submission.status, "Pending")
        self.assertContains(self.client.get(reverse("submissions")), "Medium")
        self.available.refresh_from_db()
        self.assertEqual(self.available.energy_level, "")
        self.assertFalse(SubmissionForm({}).is_valid())
        self.assertFalse(SubmissionForm({"energy_level": "Extreme"}).is_valid())

    def test_medical_unknown_valid_and_notes_removed(self):
        form = AnimalForm(
            self.animal_form_data(vaccination_status="Unknown", fleas_status="Unknown"),
            instance=self.available,
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.assertNotIn("vaccination_notes", form.fields)
        self.assertNotIn("vaccination_notes", {f.name for f in Animal._meta.fields})
        for field in ["vaccination_status", "fleas_status"]:
            form = AnimalForm(
                self.animal_form_data(**{field: ""}), instance=self.available
            )
            self.assertFalse(form.is_valid())
            self.assertIn(field, form.errors)

    def test_editor_private_markers_and_behavior_group(self):
        self.client.force_login(self.employee)
        page = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        self.assertContains(page, "behavior-editor", count=1)
        self.assertContains(page, "<legend>Temperament</legend>", html=True)
        self.assertContains(page, "<legend>Good with</legend>", html=True)
        self.assertContains(page, 'name="energy_level"', count=1)
        self.assertContains(page, "private-editor-field")
        self.assertContains(page, "Staff only")
        self.assertNotContains(page, "Vaccination notes")
