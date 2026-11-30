"""Input granularity, metric persistence and unit preference without rounding drift."""

from decimal import Decimal
from django.test import TestCase, RequestFactory, override_settings
from django.urls import reverse
from shelter.forms import AnimalForm
from shelter.measurements import preferred_units, display_measurement
from shelter.models import Animal
from . import test_django_app as fixtures


@override_settings(DEFAULT_MEASUREMENT_UNITS="imperial")
class MeasurementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    animal_form_data = fixtures.TailTrailsTests.animal_form_data

    def form(self, **overrides):
        return AnimalForm(
            self.animal_form_data(**overrides),
            instance=self.available,
            user=self.employee,
        )

    def test_weeks_require_whole_numbers_in_form_and_model(self):
        form = self.form(age="2.5", age_unit="Weeks")
        self.assertFalse(form.is_valid())
        self.assertIn("age", form.errors)
        form = self.form(age="2", age_unit="Weeks")
        self.assertTrue(form.is_valid(), form.errors)
        for unit in ("Months", "Years"):
            form = self.form(age="2.5", age_unit=unit)
            self.assertTrue(form.is_valid(), form.errors)
        self.available.age = Decimal("2.5")
        self.available.age_unit = "Weeks"
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            self.available.clean()

    def test_compact_age_and_measurement_fields_render_once(self):
        self.client.force_login(self.employee)
        page = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        self.assertContains(page, 'class="quantity-row"')
        self.assertContains(page, 'data-measurement="weight"')
        self.assertContains(page, 'data-measurement="height"')
        for field in (
            "age",
            "age_unit",
            "sex",
            "weight",
            "height",
            "weight_source",
            "height_source",
            "weight_lb",
            "weight_oz",
            "height_in",
        ):
            self.assertContains(page, f'name="{field}"', count=1)
        self.assertEqual(page.context["form"].weight_units, "imperial")

    def test_imperial_entry_converts_to_metric_with_half_up_rounding(self):
        form = self.form(
            weight_source="imperial",
            weight_lb="10",
            weight_oz="8.5",
            height_source="imperial",
            height_in="2.5",
        )
        self.assertTrue(form.is_valid(), form.errors)
        animal = form.save()
        self.assertEqual(animal.weight, Decimal("4.777"))
        self.assertEqual(animal.height, Decimal("6.4"))
        self.assertEqual(animal.weight_input_unit, "imperial")
        self.assertEqual(animal.height_input_unit, "imperial")

    def test_metric_granularity_stays_grams_and_millimeters(self):
        form = self.form(weight="1.234", height="12.3")
        self.assertTrue(form.is_valid(), form.errors)
        animal = form.save()
        self.assertEqual(animal.weight, Decimal("1.234"))
        self.assertEqual(animal.height, Decimal("12.3"))
        form = self.form(weight="1.2345", height="12.34")
        self.assertFalse(form.is_valid())
        self.assertIn("weight", form.errors)
        self.assertIn("height", form.errors)

    def test_imperial_fields_reject_negative_fractional_pounds_excess_precision_and_ounces(
        self,
    ):
        for overrides, error in (
            ({"weight_lb": "1.5"}, "weight_lb"),
            ({"weight_lb": "-1"}, "weight_lb"),
            ({"weight_oz": "16"}, "weight_oz"),
            ({"weight_oz": "1.23"}, "weight_oz"),
            ({"weight_oz": "-1"}, "weight_oz"),
            ({"height_in": "1.23"}, "height_in"),
            ({"height_in": "-1"}, "height_in"),
        ):
            with self.subTest(overrides=overrides):
                form = self.form(
                    weight_source="imperial", height_source="imperial", **overrides
                )
                self.assertFalse(form.is_valid())
                self.assertIn(error, form.errors)

    def test_oversized_imperial_values_are_checked_against_metric_storage_limits(self):
        form = self.form(weight_source="imperial", weight_lb="220463", weight_oz="15.9")
        self.assertFalse(form.is_valid())
        self.assertIn("weight", form.errors)
        form = self.form(height_source="imperial", height_in="39370.1")
        self.assertFalse(form.is_valid())
        self.assertIn("height_in", form.errors)

    def test_blank_and_zero_measurements_are_distinct(self):
        form = self.form(weight_source="imperial", height_source="imperial")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["weight"])
        self.assertIsNone(form.cleaned_data["height"])
        form = self.form(
            weight_source="imperial",
            height_source="imperial",
            weight_lb="0",
            weight_oz="0.0",
            height_in="0.0",
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["weight"], 0)
        self.assertEqual(form.cleaned_data["height"], 0)

    def test_switch_only_submission_preserves_saved_metric_and_input_origin(self):
        Animal.objects.filter(pk=self.available.pk).update(
            weight=Decimal("0.333"),
            height=Decimal("11.1"),
            weight_input_unit="imperial",
            height_input_unit="metric",
        )
        self.available.refresh_from_db()
        form = self.form(
            weight="0.333",
            height="11.1",
            weight_lb="0",
            weight_oz="11.7",
            height_in="4.4",
            weight_display_unit="imperial",
            height_display_unit="imperial",
        )
        self.assertTrue(form.is_valid(), form.errors)
        animal = form.save()
        self.assertEqual(animal.weight, Decimal("0.333"))
        self.assertEqual(animal.height, Decimal("11.1"))
        self.assertEqual(animal.weight_input_unit, "imperial")
        self.assertEqual(animal.height_input_unit, "metric")

    def test_inactive_display_values_do_not_replace_authoritative_inputs(self):
        form = self.form(
            weight="1.234",
            weight_lb="999999",
            weight_oz="100",
            height="3.4",
            height_in="-4",
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["weight"], Decimal("1.234"))
        self.assertEqual(form.cleaned_data["height"], Decimal("3.4"))
        form = self.form(
            weight="invalid",
            height="invalid",
            weight_source="imperial",
            height_source="imperial",
            weight_lb="1",
            weight_oz="0",
            height_in="1",
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["weight"], Decimal("0.454"))

    def test_metric_source_view_preserves_more_precision_with_recorded_value(self):
        self.available.weight = Decimal("10.000")
        self.available.height = Decimal("10.0")
        result = display_measurement(self.available, "weight", "imperial")
        self.assertIn("22 lb", result["text"])
        self.assertIn("10 kg", result["note"])
        result = display_measurement(self.available, "height", "imperial")
        self.assertEqual(result["text"], "3.937008 in")
        self.assertIn("10 cm", result["note"])
        self.available.height_input_unit = "imperial"
        result = display_measurement(self.available, "height", "imperial")
        self.assertEqual(result["text"], "3.9 in")
        self.assertEqual(result["note"], "")

    @override_settings(DEFAULT_MEASUREMENT_UNITS="metric")
    def test_env_default_and_viewer_preference_priority(self):
        factory = RequestFactory()
        self.assertEqual(preferred_units(factory.get("/")), "metric")
        request = factory.get("/?units=imperial")
        request.COOKIES["tailtrails_units"] = "metric"
        self.assertEqual(preferred_units(request), "imperial")
        request = factory.get("/")
        request.COOKIES["tailtrails_units"] = "imperial"
        self.assertEqual(preferred_units(request), "imperial")
        request = factory.get("/?units=invalid")
        request.COOKIES["tailtrails_units"] = "invalid"
        self.assertEqual(preferred_units(request), "metric")

    def test_profile_unit_switch_is_read_only_sets_preference_and_keeps_search_context(
        self,
    ):
        Animal.objects.filter(pk=self.available.pk).update(
            weight=Decimal("1.234"), height=Decimal("12.3")
        )
        page = self.client.get(
            reverse("animal_profile", args=[self.available.pk]),
            {"units": "imperial", "species": "Dog", "view": "rows"},
        )
        self.assertEqual(page.cookies["tailtrails_units"].value, "imperial")
        self.assertContains(page, 'name="species" value="Dog"')
        self.assertContains(page, 'name="view" value="rows"')
        self.assertContains(page, "Converted from 1.234 kg.")
        page = self.client.get(
            reverse("animal_profile", args=[self.available.pk]), {"units": "metric"}
        )
        self.assertContains(page, "1.234 kg")
        self.assertContains(page, "12.3 cm")
        self.available.refresh_from_db()
        self.assertEqual(self.available.weight, Decimal("1.234"))
        self.client.force_login(self.employee)
        page = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        self.assertEqual(page.context["form"].weight_units, "metric")

    def test_http_edit_uses_imperial_values_and_integration_keeps_metric_columns(self):
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(
                weight_source="imperial",
                height_source="imperial",
                weight_lb="10",
                weight_oz="8.5",
                height_in="2.5",
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.available.refresh_from_db()
        self.assertEqual(self.available.weight, Decimal("4.777"))
        self.assertEqual(self.available.height, Decimal("6.4"))
        page = self.client.get(
            reverse("animal_profile", args=[self.available.pk]), {"units": "imperial"}
        )
        self.assertContains(page, "10 lb 8.5 oz")
        self.assertContains(page, "2.5 in")

    def test_missing_or_invalid_authoritative_unit_is_rejected(self):
        for source in ("", "unknown"):
            form = self.form(weight_source=source)
            self.assertFalse(form.is_valid())
            self.assertIn("weight_source", form.errors)

    def test_saved_zero_measurement_is_editable_and_never_uses_scientific_pounds(self):
        Animal.objects.filter(pk=self.available.pk).update(
            weight=Decimal("0.000"), height=Decimal("0.0")
        )
        self.available.refresh_from_db()
        form = self.form(weight="0.000", height="0.0")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.initial["weight_lb"], "0")
        self.assertTrue(
            display_measurement(self.available, "weight", "imperial")[
                "text"
            ].startswith("0 lb ")
        )
