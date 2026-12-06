import tempfile
import base64
import io
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from asgiref.sync import async_to_sync
from .editor_client import EditorTestCase

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.conf import settings
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.datastructures import MultiValueDict
from django.utils.translation import override
from PIL import Image
from shelter.branding import favicon_urls
from shelter.diagnostics import format_bytes
from shelter.forms import AnimalForm
from shelter.images import store_cropped_photo
from shelter.models import (
    BrandingUploadSession,
    Animal,
    AnimalPhoto,
    Organization,
    Installation,
    PhotoUploadBatch,
    Submission,
    SubmissionPhoto,
    User,
)

PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def make_png(size, color):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, format="PNG")
    return output.getvalue()


def make_heic(size=(64, 48), color=(40, 120, 180)):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, format="HEIF", quality=85)
    return output.getvalue()


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())

class TailTrailsTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        Installation.objects.create(mode="demo", completed_at=timezone.now())
        Organization.objects.create()
        cls.admin = User.objects.create_user(
            username="admin@test.com",
            email="admin@test.com",
            password="Trail123!",
            full_name="Admin User",
            phone="5555550100",
            role="Administrator",
        )
        cls.employee = User.objects.create_user(
            username="employee@test.com",
            email="employee@test.com",
            password="Trail123!",
            full_name="Employee User",
            phone="5555550101",
            role="Employee",
        )
        cls.volunteer = User.objects.create_user(
            username="volunteer@test.com",
            email="volunteer@test.com",
            password="Trail123!",
            full_name="Volunteer User",
            phone="5555550102",
            role="Volunteer",
        )
        cls.available = Animal.objects.create(
            animal_id="TT-2001",
            name="Milo",
            species="Dog",
            breed="Mix",
            age=3,
            age_unit="Years",
            sex="Male",
            intake_date=date.today(),
            intake_type="Stray",
            intake_location="Main",
            held_at="Kennel",
            kennel_location="North",
            kennel_id="A1",
            placed_date=date.today(),
            color="Tan",
            spay_status="Spayed/Neutered",
            status="Available",
            public_description="Friendly dog",
        )
        cls.hidden = Animal.objects.create(
            animal_id="TT-2002",
            name="Hidden",
            species="Cat",
            breed="Mix",
            age=2,
            age_unit="Years",
            sex="Female",
            intake_date=date.today(),
            intake_type="Transfer",
            intake_location="Main",
            held_at="Kennel",
            kennel_location="North",
            kennel_id="C1",
            placed_date=date.today(),
            color="Black",
            spay_status="Spayed/Neutered",
            status="Not Available",
        )
        AnimalPhoto.objects.create(
            animal=cls.available,
            external_url="https://example.com/one.jpg",
            position=0,
            is_published=True,
        )
        AnimalPhoto.objects.create(
            animal=cls.available,
            external_url="https://example.com/two.jpg",
            position=1,
            is_published=True,
        )

    def login(self, user):
        self.client.force_login(user)

    def test_new_animal_profile_saves(self):
        self.login(self.employee)
        response = self.client.post(
            reverse("animal_new"), self.animal_form_data(name="New arrival")
        )
        if response.status_code == 200:
            self.fail(str(response.context["form"].errors))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Animal.objects.filter(name="New arrival").exists())

    def deceased_data(self, **overrides):
        data = self.animal_form_data(
            status="Deceased",
            deceased_reason="Natural causes",
            deceased_confirm="on",
            deceased_password="Trail123!",
        )
        data.update(overrides)
        return data

    def test_deceased_requires_reason_confirmation_and_correct_password(self):
        self.login(self.employee)
        url = reverse("animal_edit", args=[self.available.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        for data in (
            self.deceased_data(deceased_password="wrong"),
            self.deceased_data(deceased_confirm=""),
            self.deceased_data(deceased_reason=""),
        ):
            self.assertEqual(self.client.post(url, data).status_code, 200)
            self.available.refresh_from_db()
            self.assertEqual(self.available.status, "Available")
        self.assertEqual(self.client.post(url, self.deceased_data()).status_code, 302)
        self.available.refresh_from_db()
        self.assertEqual(self.available.status, "Deceased")
        self.assertEqual(self.available.deceased_reason, "Natural causes")
        self.assertEqual(self.available.deceased_by, self.employee)
        self.assertIsNotNone(self.available.deceased_at)

    def test_volunteer_cannot_confirm_deceased(self):
        self.login(self.volunteer)
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]), self.deceased_data()
        )
        self.assertEqual(response.status_code, 403)

    def test_deceased_selection_needs_confirmation(self):
        self.login(self.employee)
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(status="Deceased"),
        )
        self.assertEqual(response.status_code, 200)
        self.available.refresh_from_db()
        self.assertEqual(self.available.status, "Available")

    def test_confirmed_status_is_permanent_in_model_and_database(self):
        from django.core.exceptions import ValidationError
        from django.db import DatabaseError, transaction

        self.login(self.admin)
        self.client.post(
            reverse("animal_edit", args=[self.available.pk]), self.deceased_data()
        )
        self.available.refresh_from_db()
        self.available.status = "Available"
        with self.assertRaises(ValidationError):
            self.available.save()
        with self.assertRaises(DatabaseError), transaction.atomic():
            Animal.objects.filter(pk=self.available.pk).update(status="Available")
        with self.assertRaises(DatabaseError), transaction.atomic():
            Animal.objects.filter(pk=self.available.pk).update(
                deceased_reason="Changed reason"
            )
        self.available.refresh_from_db()
        self.assertEqual(self.available.status, "Deceased")

    def test_archived_records_are_hidden_except_signed_in_opt_in(self):
        Animal.objects.filter(pk=self.available.pk).update(is_archived=True, general_notes="Private archived note")
        published = AnimalPhoto(animal=self.available, is_published=True)
        unpublished = AnimalPhoto(animal=self.available, is_published=False)
        store_cropped_photo(published, make_png((160, 120), "purple"), "published.png")
        store_cropped_photo(unpublished, make_png((160, 120), "green"), "private.png")
        published_url = reverse("media_file", args=[published.image.name])
        unpublished_url = reverse("media_file", args=[unpublished.image.name])
        profile = reverse("animal_profile", args=[self.available.pk])
        self.assertEqual(self.client.get(profile).status_code, 404)
        self.assertEqual(self.client.get(published_url).status_code, 404)
        self.assertNotContains(self.client.get(reverse("home")), "Milo")
        self.assertEqual(
            len(
                self.client.get(reverse("animals") + "?include_archived=1").context[
                    "animals"
                ]
            ),
            0,
        )
        self.login(self.volunteer)
        archive = self.client.get(profile)
        self.assertContains(archive, "Archived record")
        self.assertNotContains(archive, "Private archived note")
        self.assertNotContains(archive, "Submit an update")
        self.assertEqual(self.client.get(published_url).status_code, 200)
        self.assertEqual(self.client.get(unpublished_url).status_code, 404)
        self.assertEqual(self.client.get(reverse("original_photo", args=["animal", published.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("animal_edit", args=[self.available.pk])).status_code, 403)
        search = reverse("animals")
        self.assertNotIn(self.available, self.client.get(search).context["animals"])
        page = self.client.get(search, {"include_archived": "1", "status": "Available", "view": "rows"})
        self.assertContains(page, 'name="include_archived"')
        self.assertContains(page, '<select name="status"')
        self.assertContains(page, "Archived</small>")
        self.assertEqual(list(page.context["animals"]), [self.available])
        self.assertEqual(
            self.client.get(
                reverse("submit_update", args=[self.available.pk])
            ).status_code,
            404,
        )
        self.login(self.employee)
        default = self.client.get(reverse("animals"))
        self.assertNotIn(self.available.pk, [a.pk for a in default.context["animals"]])
        self.assertContains(default, 'class="search-filter-footer"')
        self.assertRegex(
            default.content.decode(),
            r'data-search-clear>Clear</a>\s*</div>\s*<label class="checkbox-option" for="id_include_archived">',
        )
        self.assertContains(default, '<label class="checkbox-option" for="id_include_archived"><input type="checkbox" name="include_archived" value="1" id="id_include_archived"><span>Include archived records</span></label>', html=True)
        included = self.client.get(
            reverse("animals") + "?include_archived=1&sort=name_desc"
        )
        self.assertIn(self.available.pk, [a.pk for a in included.context["animals"]])
        self.assertTrue(included.context["filter_form"]["include_archived"].value())
        for value in ("0", "true", "on"):
            with self.subTest(value=value):
                page = self.client.get(reverse("animals"), {"include_archived": value})
                self.assertFalse(page.context["filter_form"]["include_archived"].value())
                self.assertNotIn(self.available, page.context["animals"])
        self.assertContains(self.client.get(profile), "Archived record")

    def test_archive_and_restore_does_not_reverse_deceased(self):
        self.login(self.admin)
        self.client.post(
            reverse("animal_edit", args=[self.available.pk]), self.deceased_data()
        )
        url = reverse("animal_edit", args=[self.available.pk])
        for archived in (True, False):
            data = self.animal_form_data(status="Available")
            if archived:
                data["is_archived"] = "on"
            self.assertEqual(self.client.post(url, data).status_code, 302)
            self.available.refresh_from_db()
            self.assertEqual(self.available.is_archived, archived)
            self.assertEqual(self.available.status, "Deceased")

    def test_create_new_profile_with_photo_opens_crop_batch(self):
        self.login(self.employee)
        upload = SimpleUploadedFile("arrival.png", PNG_BYTES, content_type="image/png")
        response = self.client.post(
            reverse("animal_new"),
            self.animal_form_data(name="New photo arrival", photos=upload),
        )
        self.assertEqual(response.status_code, 302)
        animal = Animal.objects.get(name="New photo arrival")
        self.assertTrue(animal.photo_upload_batches.exists())
        self.assertIn("photo-batches", response.url)

    def test_create_deceased_profile_and_missing_field_summary(self):
        self.login(self.employee)
        response = self.client.post(
            reverse("animal_new"), self.deceased_data(name="Deceased arrival")
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Animal.objects.get(name="Deceased arrival").status, "Deceased")
        response = self.client.post(
            reverse("animal_new"), self.animal_form_data(name="", public_description="")
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The profile was not saved")
        self.assertContains(response, "Required when the animal is available")

    def animal_form_data(self, **overrides):
        data = {
            "name": "Milo",
            "species": "Dog",
            "breed": "Mix",
            "age": "3",
            "age_unit": "Years",
            "weight_source": "metric",
            "height_source": "metric",
            "sex": "Male",
            "intake_date": date.today(),
            "intake_type": "Stray",
            "intake_location": "Main",
            "held_at": "Kennel",
            "kennel_location": "North",
            "kennel_id": "A1",
            "placed_date": date.today(),
            "color": ["Tan"],
            "spay_status": "Spayed/Neutered",
            "status": "Available",
            "public_description": "Friendly dog",
            "vaccination_status": "Up to Date",
            "heartworm_status": "Unknown",
            "fleas_status": "Negative",
            "house_trained": "Unknown",
            "leash_skills": "Unknown",
        }
        data.update(overrides)
        return data

    def test_medical_statuses_are_required_without_invented_defaults(self):
        self.login(self.employee)
        form = AnimalForm()
        for name in ("fleas_status", "heartworm_status", "vaccination_status"):
            self.assertTrue(form.fields[name].required)
            self.assertEqual(list(form.fields[name].choices)[0][0], "")
            data = self.animal_form_data(name="Missing medical value")
            data.pop(name)
            response = self.client.post(reverse("animal_new"), data)
            self.assertEqual(response.status_code, 200)
            self.assertIn(name, response.context["form"].errors)
        self.assertFalse(Animal.objects.filter(name="Missing medical value").exists())
        page = self.client.get(reverse("animal_new"))
        self.assertContains(page, "Fleas *")
        self.assertContains(page, "Heartworm status *")
        self.assertContains(page, "Vaccination status *")

    def test_blank_vaccination_status_cannot_be_saved_on_edit(self):
        self.login(self.employee)
        Animal.objects.filter(pk=self.available.pk).update(
            vaccination_status="In Progress"
        )
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(
                animal_id=self.available.animal_id, vaccination_status=""
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("vaccination_status", response.context["form"].errors)
        self.available.refresh_from_db()
        self.assertEqual(self.available.vaccination_status, "In Progress")

    def test_negative_animal_quantities_cannot_be_created_or_saved(self):
        self.login(self.employee)
        for field in ("age", "weight", "height", "litter_size"):
            with self.subTest(field=field):
                extra = {field: "-1"}
                if field == "litter_size":
                    extra.update(spay_status="Nursing", litter_dob=date.today())
                for url in (
                    reverse("animal_new"),
                    reverse("animal_edit", args=[self.available.pk]),
                ):
                    response = self.client.post(url, self.animal_form_data(**extra))
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(field, response.context["form"].errors)
        self.available.refresh_from_db()
        self.assertEqual(self.available.age, 3)
        valid = AnimalForm(
            data=self.animal_form_data(age="0", weight="0", height="0"),
            user=self.employee,
        )
        self.assertTrue(valid.is_valid(), valid.errors)

    def test_numeric_inputs_have_unsigned_controls_and_no_wheel_increment(self):
        form = AnimalForm()
        for name, precision in (
            ("age", 1),
            ("weight", 3),
            ("height", 1),
            ("litter_size", 0),
        ):
            self.assertEqual(form.fields[name].widget.input_type, "text")
            self.assertEqual(
                form.fields[name].widget.attrs["data-nonnegative-decimal"],
                str(precision),
            )
            self.assertGreaterEqual(form.fields[name].min_value, 0)

    def test_intake_dropdown_and_stray_fields_ignore_inactive_input(self):
        from shelter.animal_options import INTAKES

        form = AnimalForm(
            data=self.animal_form_data(
                intake_type="Owner Surrender",
                intake_location="Forged stray location",
                previous_owner="Former owner",
            ),
            user=self.employee,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.fields["intake_location"].disabled)
        self.assertFalse(form.fields["previous_owner"].disabled)
        self.assertEqual(form.cleaned_data["intake_location"], "")
        self.assertEqual(form.cleaned_data["previous_owner"], "Former owner")
        self.assertEqual(len(INTAKES), 6)
        stray = AnimalForm(
            data=self.animal_form_data(intake_location=""), user=self.employee
        )
        self.assertFalse(stray.is_valid())
        self.assertIn("intake_location", stray.errors)

    def test_foster_requires_contact_fields_and_ignores_kennel_fields(self):
        invalid = AnimalForm(
            data=self.animal_form_data(
                held_at="Foster Home", kennel_location="", kennel_id=""
            ),
            user=self.employee,
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("foster_phone", invalid.errors)
        self.assertIn("foster_email", invalid.errors)
        valid = AnimalForm(
            data=self.animal_form_data(
                held_at="Foster Home",
                kennel_location="",
                kennel_id="",
                foster_phone="(619) 555-0100",
                foster_email="foster@example.test",
            ),
            user=self.employee,
        )
        self.assertTrue(valid.is_valid(), valid.errors)
        self.assertTrue(valid.fields["kennel_id"].disabled)
        self.assertEqual(valid.fields["kennel_location"].label, "Kennel location")

    def test_nursing_requires_litter_size_with_optional_dates(self):
        invalid = AnimalForm(
            data=self.animal_form_data(spay_status="Nursing"), user=self.employee
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("litter_size", invalid.errors)
        self.assertNotIn("litter_dob", invalid.errors)
        self.assertFalse(invalid.fields["litter_dob"].required)
        self.assertFalse(invalid.fields["litter_weaning_date"].required)
        valid = AnimalForm(
            data=self.animal_form_data(
                spay_status="Nursing", litter_size="3", litter_dob="2026-11-01"
            ),
            user=self.employee,
        )
        self.assertTrue(valid.is_valid(), valid.errors)
        not_nursing = AnimalForm(
            data=self.animal_form_data(litter_size="invalid", litter_dob="invalid"),
            user=self.employee,
        )
        self.assertTrue(not_nursing.is_valid(), not_nursing.errors)
        self.assertIsNone(not_nursing.cleaned_data["litter_size"])

    def test_microchip_checkbox_controls_id_requirement(self):
        missing = AnimalForm(
            data=self.animal_form_data(has_microchip="on", microchip=""),
            user=self.employee,
        )
        self.assertFalse(missing.is_valid())
        self.assertIn("microchip", missing.errors)
        present = AnimalForm(
            data=self.animal_form_data(has_microchip="on", microchip="123456789"),
            user=self.employee,
        )
        self.assertTrue(present.is_valid(), present.errors)
        unchecked = AnimalForm(
            data=self.animal_form_data(microchip="ignored"), user=self.employee
        )
        self.assertTrue(unchecked.is_valid(), unchecked.errors)
        self.assertEqual(unchecked.cleaned_data["microchip"], "")

    def test_multicolor_custom_breed_and_patterns_save_and_search(self):
        self.login(self.employee)
        response = self.client.post(
            reverse("animal_new"),
            self.animal_form_data(
                name="Multicolor arrival",
                breed="Labrador Retriever, Custom Mix",
                coat_pattern="Brindle, Bicolor",
                color=["Black", "White"],
            ),
        )
        self.assertEqual(response.status_code, 302)
        animal = Animal.objects.get(name="Multicolor arrival")
        self.assertEqual(animal.color, "Black, White")
        self.assertEqual(animal.breed, "Labrador Retriever, Custom Mix")
        self.assertEqual(animal.coat_pattern, "Brindle, Bicolor")
        page = self.client.get(reverse("animals") + "?color=White")
        self.assertIn(animal.pk, [a.pk for a in page.context["animals"]])

    def test_medical_selects_defaults_and_species_conditional_leash(self):
        form = AnimalForm()
        for name in (
            "vaccination_status",
            "fleas_status",
            "house_trained",
            "leash_skills",
            "heartworm_status",
            "coat_length",
        ):
            self.assertIn(("", "---------"), list(form.fields[name].choices))
        other_species = AnimalForm(
            data=self.animal_form_data(
                species="Other", leash_skills="invalid", age_unit="Weeks"
            ),
            user=self.employee,
        )
        self.assertTrue(other_species.is_valid(), other_species.errors)
        self.assertTrue(other_species.fields["leash_skills"].disabled)
        invalid = AnimalForm(
            data=self.animal_form_data(
                vaccination_status="anything",
                fleas_status="anything",
                house_trained="anything",
            ),
            user=self.employee,
        )
        self.assertFalse(invalid.is_valid())
        for field in ("vaccination_status", "fleas_status", "house_trained"):
            self.assertIn(field, invalid.errors)

    def test_age_sort_accounts_for_weeks_months_and_years(self):
        self.login(self.employee)
        Animal.objects.filter(pk=self.available.pk).update(age=8, age_unit="Weeks")
        Animal.objects.filter(pk=self.hidden.pk).update(age=1, age_unit="Years")
        animals = list(
            self.client.get(reverse("animals") + "?sort=age_asc").context["animals"]
        )
        self.assertEqual([a.pk for a in animals], [self.available.pk, self.hidden.pk])

    def test_color_options_and_coat_length(self):
        form = AnimalForm()
        self.assertEqual(
            [value for value, label in form.fields["color"].choices],
            [
                "Black",
                "White",
                "Blue/Gray",
                "Red/Orange",
                "Tan",
                "Cream",
                "Brown",
                "Silver",
            ],
        )
        self.assertEqual(
            [value for value, label in form.fields["coat_length"].choices],
            ["", "Hairless", "Short", "Medium", "Long"],
        )
        data = self.animal_form_data(
            color=["Blue/Gray", "Red/Orange"],
            coat_length="Medium",
            heartworm_status="Unknown",
        )
        valid = AnimalForm(data=data, user=self.employee)
        self.assertTrue(valid.is_valid(), valid.errors)
        self.assertEqual(valid.cleaned_data["color"], "Blue/Gray, Red/Orange")
        invalid = AnimalForm(
            data=self.animal_form_data(color=["Unknown"], coat_length="Curly"),
            user=self.employee,
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("color", invalid.errors)
        self.assertIn("coat_length", invalid.errors)

    def test_metric_measurements_enforce_gram_and_mm_precision(self):
        from decimal import Decimal

        form = AnimalForm(
            data=self.animal_form_data(weight="12.345", height="45.6"),
            user=self.employee,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["weight"], Decimal("12.345"))
        self.assertEqual(form.cleaned_data["height"], Decimal("45.6"))
        invalid = AnimalForm(
            data=self.animal_form_data(weight="12.3456", height="45.67"),
            user=self.employee,
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("weight", invalid.errors)
        self.assertIn("height", invalid.errors)
        negative = AnimalForm(
            data=self.animal_form_data(weight="-1", height="-1"), user=self.employee
        )
        self.assertFalse(negative.is_valid())
        self.assertIn("weight", negative.errors)
        self.assertIn("height", negative.errors)
        for name in ("weight", "height"):
            self.assertEqual(form.fields[name].widget.input_type, "text")
            self.assertEqual(form.fields[name].widget.attrs["inputmode"], "decimal")
        self.assertEqual(
            list(form.fields["spay_status"].choices)[-1], ("Unknown", "Unknown")
        )

    def test_foster_contact_information_is_staff_only(self):
        Animal.objects.filter(pk=self.available.pk).update(
            held_at="Foster Home",
            foster_phone="619-555-0199",
            foster_email="private-foster@example.test",
        )
        url = reverse("animal_profile", args=[self.available.pk])
        public = self.client.get(url)
        self.assertNotContains(public, "619-555-0199")
        self.assertNotContains(public, "private-foster@example.test")
        self.login(self.volunteer)
        self.assertNotContains(self.client.get(url), "private-foster@example.test")
        self.login(self.employee)
        self.assertContains(self.client.get(url), "private-foster@example.test")

    def finalize_latest_batch(self, user, orientation="landscape", crop=None):
        batch = PhotoUploadBatch.objects.filter(user=user).latest("created_at")
        data = {}
        for photo in batch.photos.all():
            data[f"orientation_{photo.pk}"] = orientation
            data[f"crop_{photo.pk}"] = crop or '{"x":0,"y":0,"width":1,"height":1}'
        response = self.client.post(reverse("photo_batch_crop", args=[batch.pk]), data)
        batch.refresh_from_db()
        self.assertEqual(batch.status, PhotoUploadBatch.Status.COMPLETED)
        return response

    def test_public_only_sees_available_animals(self):
        page = self.client.get(reverse("animals"))
        self.assertContains(page, "Milo")
        self.assertNotContains(page, "Hidden")
        self.assertContains(page, "<h3>Milo</h3>", html=True)
        self.assertNotContains(page, "photo-name")
        self.assertEqual(
            self.client.get(
                reverse("animal_profile", args=[self.hidden.pk])
            ).status_code,
            404,
        )

    def test_home_and_search_cards_show_animal_names(self):
        home = self.client.get(reverse("home"))
        search = self.client.get(reverse("animals"))
        self.assertContains(home, "<h3>Milo</h3>", html=True)
        self.assertContains(search, "<h3>Milo</h3>", html=True)
        self.assertNotContains(home, "photo-name")
        self.assertNotContains(search, "photo-name")

    def test_public_header_and_card_label_styles_are_explicit(self):
        css = (settings.BASE_DIR / "static" / "style.css").read_text()
        self.assertIn(".topbar .button.ghost", css)
        self.assertIn("color:var(--primary)!important", css)
        self.assertIn("aspect-ratio:4/3", css)
        self.assertNotIn(".photo-name", css)

    def test_default_branding_generates_standard_favicon_variants(self):
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'rel="icon" type="image/png" sizes="32x32"')
        self.assertContains(page, 'rel="apple-touch-icon" sizes="180x180"')
        generated = sorted(Path(settings.MEDIA_ROOT).glob("branding/generated/*.png"))
        self.assertEqual(len(generated), 2)
        self.assertEqual(
            sorted(Image.open(path).size for path in generated), [(32, 32), (180, 180)]
        )

    def test_default_favicon_replaces_cached_pre_svg_heart(self):
        import hashlib
        from django.template.loader import render_to_string

        organization = Organization.current()
        legacy_key = hashlib.sha256(
            f"{organization.pk}|default-heart|{organization.primary_color}".encode()
        ).hexdigest()[:12]
        old_path = Path(settings.MEDIA_ROOT) / f"branding/generated/org-{organization.pk}-{legacy_key}-32.png"
        old_path.parent.mkdir(parents=True, exist_ok=True)
        old_path.write_bytes(b"old icon")
        urls = favicon_urls(organization)
        self.assertNotIn(legacy_key, urls["favicon_32_url"])
        self.assertFalse(old_path.exists())
        svg = render_to_string("default_favicon.svg", {"background": "#245c4a"})
        self.assertIn(render_to_string("_heart_path.html").strip(), svg)
        with Image.open(next(old_path.parent.glob("*-32.png"))) as icon:
            self.assertEqual(icon.convert("RGB").getpixel((16, 16)), (255, 255, 255))
            self.assertEqual(icon.convert("RGB").getpixel((0, 0)), (36, 92, 74))

    def test_missing_favicon_uses_bundled_icon_without_losing_organization_name(self):
        organization = Organization.current()
        organization.name = "Rainier Animal Center"
        organization.favicon = "branding/missing-favicon.png"
        organization.save(update_fields=["name", "favicon"])
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'rel="icon" type="image/svg+xml"')
        self.assertContains(page, organization.name)

    def test_uploaded_favicon_overrides_logo_and_refreshes_variants(self):
        organization = Organization.current()
        organization.logo = SimpleUploadedFile(
            "logo.png", make_png((80, 80), (30, 80, 210)), content_type="image/png"
        )
        organization.save(update_fields=["logo"])
        logo_urls = favicon_urls(organization, force=True)
        organization.favicon = SimpleUploadedFile(
            "favicon.png", make_png((80, 80), (210, 55, 45)), content_type="image/png"
        )
        organization.save(update_fields=["favicon"])
        favicon_result = favicon_urls(organization, force=True)
        self.assertNotEqual(
            logo_urls["favicon_32_url"], favicon_result["favicon_32_url"]
        )
        generated_32 = next(
            Path(settings.MEDIA_ROOT).glob("branding/generated/*-32.png")
        )
        with Image.open(generated_32) as icon:
            center = icon.convert("RGB").getpixel((16, 16))
        self.assertGreater(center[0], 180)
        self.assertLess(center[2], 100)

    def test_organization_settings_offer_favicon_upload_and_preview(self):
        self.login(self.admin)
        page = self.client.get(reverse("organization"))
        self.assertContains(page, 'name="favicon_upload"')
        self.assertContains(page, "Browser icon")

    def test_organization_settings_show_formats_croppers_and_color_pickers(self):
        self.login(self.admin)
        page = self.client.get(reverse("organization"))
        self.assertContains(page, "JPG or PNG, up to 25 MiB")
        self.assertContains(page, "JPG, PNG, HEIC, or HEIF")
        self.assertContains(
            page,
            'accept="image/jpeg,image/png,image/heic,image/heif,.jpg,.jpeg,.png,.heic,.heif"',
        )
        self.assertContains(page, "data-branding-cropper", count=3)
        self.assertContains(page, "data-crop-selection", count=3)
        self.assertContains(page, "data-crop-handle", count=12)
        self.assertContains(page, "crop-grid", count=12)
        self.assertNotContains(page, "data-crop-zoom")
        self.assertContains(page, 'type="color"', count=2)
        self.assertContains(page, "data-color-picker", count=2)

    def test_branding_uploads_retain_originals_and_generate_cropped_assets(self):
        self.login(self.admin)
        response = self.client.post(
            reverse("organization"),
            {
                "name": "Second Chance Animal Center",
                "primary_color": "#245C4A",
                "secondary_color": "#D47A45",
                "logo_upload": SimpleUploadedFile(
                    "wide-logo.png",
                    make_png((600, 300), (20, 140, 90)),
                    content_type="image/png",
                ),
                "banner_upload": SimpleUploadedFile(
                    "banner.png",
                    make_png((900, 900), (150, 60, 40)),
                    content_type="image/png",
                ),
                "favicon_upload": SimpleUploadedFile(
                    "icon.png",
                    make_png((300, 500), (50, 80, 190)),
                    content_type="image/png",
                ),
                "logo_crop": '{"x":0.25,"y":0,"width":0.5,"height":1}',
                "banner_crop": '{"x":0,"y":0.333333,"width":1,"height":0.333333}',
                "favicon_crop": '{"x":0,"y":0.2,"width":1,"height":0.6}',
            },
        )
        self.assertEqual(response.status_code, 302)
        organization = Organization.current()
        self.assertTrue(organization.logo.name.endswith(".png"))
        self.assertTrue(organization.banner.name.endswith(".jpg"))
        self.assertTrue(organization.favicon.name.endswith(".png"))
        self.assertEqual(organization.logo_original_filename, "wide-logo.png")
        self.assertEqual(organization.banner_original_filename, "banner.png")
        self.assertEqual(organization.favicon_original_filename, "icon.png")
        with Image.open(organization.logo.path) as logo:
            self.assertEqual(logo.size, (512, 512))
        with Image.open(organization.banner.path) as banner:
            self.assertEqual(banner.size, (1920, 640))

    def test_branding_ajax_save_navigates_to_clean_saved_settings(self):
        self.login(self.admin)
        self.client.post(
            reverse("branding_preview", args=["logo"]), {"action": "start"}
        )
        response = self.client.post(
            reverse("organization"),
            {
                "name": "Saved branding",
                "primary_color": "#245C4A",
                "secondary_color": "#D47A45",
                **{
                    f"{kind}_upload": SimpleUploadedFile(
                        f"{kind}.png",
                        make_png((600, 300), (20, 140, 90)),
                        content_type="image/png",
                    )
                    for kind in ("logo", "banner", "favicon")
                },
                "logo_crop": '{"x":0.25,"y":0,"width":0.5,"height":1}',
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"redirect_url": reverse("organization")})
        self.assertNotIn("branding_upload_session", self.client.session)
        self.assertFalse(BrandingUploadSession.objects.exists())
        page = self.client.get(response.json()["redirect_url"])
        self.assertContains(page, "Your organization settings were saved.")
        self.assertContains(page, "Saved branding")
        self.assertContains(page, "data-branding-session hidden")
        self.assertContains(page, 'data-crop-selection hidden tabindex="0"', count=3)
        self.assertIn("no-store", page["Cache-Control"])
        for kind in ("logo", "banner", "favicon"):
            preview = self.client.get(reverse("branding_preview", args=[kind]))
            self.assertEqual(preview.status_code, 200)
            self.assertIn("no-store", preview["Cache-Control"])
        self.assertEqual(Organization.current().logo_crop["x"], 0.25)

    def test_branding_ajax_validation_errors_do_not_redirect_or_save(self):
        self.login(self.admin)
        original_name = Organization.current().name
        response = self.client.post(
            reverse("organization"),
            {"name": "", "primary_color": "invalid", "logo_crop": "invalid"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("redirect_url", response.json())
        self.assertIn("name", response.json()["errors"])
        self.assertIn("logo_crop", response.json()["errors"])
        self.assertIn("name", response.json()["field_labels"])
        self.assertEqual(Organization.current().name, original_name)

    def test_branding_ajax_expired_image_session_rejects_save(self):
        self.login(self.admin)
        session = self.client.session
        draft = BrandingUploadSession.objects.create(
            user=self.admin, expires_at=timezone.now() - timedelta(seconds=1)
        )
        session["branding_upload_session"] = str(draft.pk)
        session.save()
        original_name = Organization.current().name
        response = self.client.post(
            reverse("organization"),
            {
                "name": "Must not save",
                "primary_color": "#245C4A",
                "secondary_color": "#D47A45",
                "logo_upload": SimpleUploadedFile(
                    "logo.png", PNG_BYTES, content_type="image/png"
                ),
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("expired", response.json()["errors"]["__all__"][0]["message"])
        self.assertEqual(Organization.current().name, original_name)

    def test_heic_branding_preview_is_server_rendered_and_admin_only(self):
        self.login(self.admin)
        response = self.client.post(
            reverse("branding_preview", args=["banner"]),
            {
                "image": SimpleUploadedFile(
                    "banner.heic", make_heic((300, 200)), content_type="image/heic"
                )
            },
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.get(response.json()["preview_url"])
        self.assertEqual(response["Content-Type"], "image/jpeg")
        with Image.open(io.BytesIO(b"".join(response.streaming_content))) as preview:
            self.assertEqual(preview.format, "JPEG")
        self.client.force_login(self.employee)
        self.assertEqual(
            self.client.get(reverse("branding_preview", args=["banner"])).status_code,
            403,
        )

    def test_animal_sorting_options_change_result_order(self):
        self.hidden.name = "alice"
        self.hidden.status = "Available"
        self.hidden.public_description = "Friendly cat"
        self.hidden.save(update_fields=["name", "status", "public_description"])
        descending = self.client.get(
            reverse("animals"), {"sort": "name_desc"}
        ).content.decode()
        ascending = self.client.get(
            reverse("animals"), {"sort": "name_asc"}
        ).content.decode()
        self.assertLess(
            descending.find("<h3>Milo</h3>"), descending.find("<h3>alice</h3>")
        )
        self.assertLess(
            ascending.find("<h3>alice</h3>"), ascending.find("<h3>Milo</h3>")
        )
        self.assertIn('value="name_desc" selected', descending)
        self.assertIn("Apply sort", descending)

    def test_gallery_renders_all_photos_and_controls(self):
        page = self.client.get(reverse("animal_profile", args=[self.available.pk]))
        self.assertContains(page, "data-gallery")
        self.assertContains(page, "https://example.com/one.jpg")
        self.assertContains(page, "https://example.com/two.jpg")
        self.assertContains(page, "data-gallery-next")
        self.assertContains(page, "data-gallery-inline-next")
        self.assertContains(page, "data-gallery-inline-prev")
        self.assertContains(page, "2 photos")

    def test_lightbox_prevents_dialog_and_page_scrolling(self):
        css = (settings.BASE_DIR / "static" / "style.css").read_text()
        script = (settings.BASE_DIR / "static" / "app.js").read_text()
        self.assertRegex(css, r"(?s)\.photo-dialog\{[^}]*overflow:hidden")
        self.assertIn(
            ".lightbox-open,.lightbox-open body{overflow:hidden!important}", css
        )
        self.assertIn("classList.add('lightbox-open')", script)
        self.assertIn("classList.remove('lightbox-open')", script)

    def test_role_boundaries(self):
        self.login(self.volunteer)
        self.assertEqual(self.client.get(reverse("animal_new")).status_code, 403)
        self.assertEqual(self.client.get(reverse("users")).status_code, 403)
        self.assertEqual(
            self.client.get(
                reverse("submit_update", args=[self.available.pk])
            ).status_code,
            200,
        )
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(reverse("submissions")).status_code, 200)
        self.assertEqual(self.client.get(reverse("users")).status_code, 403)

    def test_staff_uploads_and_removes_gallery_photo(self):
        self.login(self.employee)
        original = self.available.photos.first()
        upload = SimpleUploadedFile("new.png", PNG_BYTES, content_type="image/png")
        data = self.animal_form_data(
            remove_photo=str(original.pk), photos=upload, make_new_primary="1"
        )
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]), data
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/photo-batches/", response.url)
        self.finalize_latest_batch(self.employee)
        self.assertEqual(self.available.photos.count(), 2)
        self.assertFalse(self.available.photos.filter(pk=original.pk).exists())
        generated = self.available.photos.exclude(original_image="").get()
        self.assertFalse(generated.is_published)
        self.assertEqual(generated.original_filename, "new.png")
        self.assertTrue(generated.original_image.name.endswith(".png"))
        self.assertTrue(generated.image.name.endswith(".jpg"))
        with Image.open(generated.image.path) as web_image:
            self.assertEqual(web_image.format, "JPEG")
            self.assertEqual(web_image.size, (1600, 1200))
        self.assertEqual(
            self.client.get(
                reverse("media_file", args=[generated.original_image.name])
            ).status_code,
            404,
        )
        download = self.client.get(
            reverse("original_photo", args=["animal", generated.pk])
        )
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download["Content-Disposition"])
        self.assertIn("new.png", download["Content-Disposition"])
        profile = self.client.get(reverse("animal_profile", args=[self.available.pk]))
        self.assertNotContains(profile, generated.image.url)
        editor = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        original_url = reverse("original_photo", args=["animal", generated.pk])
        self.assertContains(editor, f'href="{original_url}"')
        self.assertContains(editor, "Download original")
        self.assertContains(editor, "Download original file for Milo photo")

    def test_external_photos_show_original_unavailable(self):
        self.login(self.employee)
        editor = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        self.assertContains(editor, "Original unavailable", count=2)
        self.assertContains(editor, 'class="photo-manager"')
        styles = (settings.BASE_DIR / "static" / "style.css").read_text()
        self.assertIn(
            "grid-template-columns:repeat(auto-fill,minmax(210px,1fr))", styles
        )
        self.assertRegex(styles, r"\.photo-preview-button\{[^}]*aspect-ratio:4/3")
        self.assertRegex(styles, r"\.photo-preview-button img\{[^}]*object-fit:contain")

    def test_heic_upload_is_retained_and_converted_to_web_jpg(self):
        self.login(self.employee)
        upload = SimpleUploadedFile(
            "shelter-photo.heic", make_heic(), content_type="image/heic"
        )
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(photos=upload, make_new_primary="1"),
        )
        self.assertEqual(response.status_code, 302)
        self.finalize_latest_batch(self.employee)
        photo = self.available.photos.exclude(original_image="").get()
        self.assertEqual(photo.original_filename, "shelter-photo.heic")
        self.assertTrue(photo.original_image.name.endswith(".heic"))
        self.assertTrue(photo.image.name.endswith(".jpg"))
        with Image.open(photo.image.path) as web_image:
            self.assertEqual(web_image.format, "JPEG")
            self.assertEqual(web_image.size, (1600, 1200))

    def test_photo_inputs_advertise_heic_and_heif(self):
        self.login(self.employee)
        editor = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        for value in ("image/heic", "image/heif", ".heic", ".heif"):
            self.assertContains(editor, value)

    def test_photo_input_is_disabled_at_twenty_bank_photos(self):
        for n in range(18):
            AnimalPhoto.objects.create(
                animal=self.available, external_url=f"https://example.com/{n}.jpg"
            )
        self.login(self.employee)
        page = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        self.assertTrue(page.context["form"].fields["photos"].widget.attrs["disabled"])
        self.assertContains(page, "The photo bank is full. Delete a photo and save before uploading another.")

    def test_selecting_two_photos_with_nineteen_existing_keeps_server_error(self):
        for n in range(17):
            AnimalPhoto.objects.create(
                animal=self.available, external_url=f"https://example.com/{n}.jpg"
            )
        self.login(self.employee)
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(
                photos=[
                    SimpleUploadedFile("one.png", PNG_BYTES, content_type="image/png"),
                    SimpleUploadedFile("two.png", make_png((120, 80), "purple"), content_type="image/png"),
                ]
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "An animal photo bank can contain no more than 20 photos."
        )
        self.assertEqual(self.available.photos.count(), 19)

    def test_upload_progress_is_accessible(self):
        self.login(self.employee)
        editor = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        self.assertContains(editor, "data-upload-progress")
        self.assertContains(editor, 'role="status"')
        self.assertContains(editor, 'aria-live="polite"')
        script = (settings.BASE_DIR / "static" / "app.js").read_text()
        self.assertIn("new XMLHttpRequest()", script)
        self.assertIn("window.TailUploads.uploadFiles", script)
        self.assertIn("Checking for duplicate photos…", script)
        self.assertIn("ready to upload", script)
        self.assertIn("Overall upload:", script)
        self.assertIn("confirmed across ${fileCount} ${fileNoun}", script)
        self.assertIn("new DOMParser().parseFromString", script)
        self.assertIn("initializePhotoEditors();", script)

    def test_successful_multi_upload_opens_crop_workspace_with_live_deadline(self):
        self.login(self.employee)
        uploads = [
            SimpleUploadedFile(
                "one.png", make_png((400, 300), (30, 90, 150)), content_type="image/png"
            ),
            SimpleUploadedFile(
                "two.png", make_png((300, 500), (160, 80, 30)), content_type="image/png"
            ),
        ]
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(photos=uploads),
        )
        self.assertEqual(response.status_code, 302)
        batch = PhotoUploadBatch.objects.get(
            user=self.employee, status=PhotoUploadBatch.Status.PENDING
        )
        self.assertEqual(batch.photos.count(), 2)
        crop_page = self.client.get(response.url)
        self.assertContains(crop_page, "Crop 2 photos")
        self.assertContains(crop_page, "data-photo-cropper", count=2)
        self.assertContains(crop_page, 'class="photo-crop-form"')
        self.assertContains(crop_page, "data-photo-crop-selection", count=2)
        self.assertContains(crop_page, "data-crop-handle", count=8)
        self.assertContains(crop_page, "crop-grid", count=8)
        self.assertNotContains(crop_page, "data-photo-crop-zoom")
        self.assertContains(crop_page, "data-batch-countdown")
        self.assertContains(crop_page, "Time remaining")
        self.assertEqual(self.available.photos.count(), 2)

    def test_expired_photo_batches_are_cleaned_with_private_files(self):
        self.login(self.employee)
        upload = SimpleUploadedFile(
            "temporary.png", PNG_BYTES, content_type="image/png"
        )
        self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(photos=upload),
        )
        batch = PhotoUploadBatch.objects.get(user=self.employee)
        pending = batch.photos.get()
        path = pending.original.path
        self.assertTrue(Path(path).exists())
        batch.expires_at = timezone.now() - timedelta(seconds=1)
        batch.save(update_fields=["expires_at"])
        with self.captureOnCommitCallbacks(execute=True):
            call_command("cleanup_photo_batches", verbosity=0)
        self.assertFalse(PhotoUploadBatch.objects.filter(pk=batch.pk).exists())
        self.assertFalse(Path(path).exists())

    def test_cancelled_photo_batch_is_discarded_immediately(self):
        self.login(self.volunteer)
        upload = SimpleUploadedFile("cancel.png", PNG_BYTES, content_type="image/png")
        self.client.post(
            reverse("submit_update", args=[self.available.pk]),
            {"observations": "Cancel me", "photos": upload},
        )
        batch = PhotoUploadBatch.objects.get(user=self.volunteer)
        path = batch.photos.get().original.path
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("photo_batch_cancel", args=[batch.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(PhotoUploadBatch.objects.filter(pk=batch.pk).exists())
        self.assertFalse(Path(path).exists())

    def test_cancelling_staff_batch_does_not_undo_saved_bank_edits(self):
        self.login(self.employee)
        existing = self.available.photos.first()
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(
                photos=SimpleUploadedFile(
                    "new.png", PNG_BYTES, content_type="image/png"
                ),
                remove_photo=str(existing.pk),
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.available.photos.filter(pk=existing.pk).exists())
        self.client.post(
            reverse(
                "photo_batch_cancel",
                args=[PhotoUploadBatch.objects.get(user=self.employee).pk],
            )
        )
        self.assertFalse(self.available.photos.filter(pk=existing.pk).exists())

    def test_example_password_uses_monospace_code_styling(self):
        page = self.client.get(reverse("login"))
        self.assertContains(page, "Password: <code>Trail123!</code>", html=True)
        css = (settings.BASE_DIR / "static" / "style.css").read_text()
        self.assertIn(".demo-note code{font-family:ui-monospace", css)

    @override_settings(PHOTO_WEB_SIZE=(900, 600))
    def test_portrait_upload_uses_exact_crop_without_letterboxing(self):
        self.login(self.employee)
        portrait = SimpleUploadedFile(
            "portrait.png",
            make_png((300, 900), (190, 35, 55)),
            content_type="image/png",
        )
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(photos=portrait, make_new_primary="1"),
        )
        self.assertEqual(response.status_code, 302)
        self.finalize_latest_batch(self.employee, orientation="portrait")
        generated = self.available.photos.exclude(original_image="").get()
        with Image.open(generated.image.path) as web_image:
            self.assertEqual(web_image.size, (600, 900))
            corner = web_image.convert("RGB").getpixel((0, 0))
            self.assertGreater(corner[0], 140)
            self.assertLess(corner[1], 90)

    def test_profile_gallery_does_not_crop_generated_orientation(self):
        css = (settings.BASE_DIR / "static" / "style.css").read_text()
        self.assertRegex(css, r"\.gallery-main img\{[^}]*object-fit:contain")

    def test_staff_can_choose_an_existing_cover_photo(self):
        self.login(self.employee)
        second = self.available.photos.order_by("position", "id")[1]
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(
                primary_photo=str(second.pk), publish_photo=[second.pk]
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.available.primary_photo.pk, second.pk)
        editor = self.client.get(reverse("animal_edit", args=[self.available.pk]))
        self.assertContains(editor, f'name="primary_photo" value="{second.pk}" checked')
        self.assertContains(editor, "Current cover")

    def test_request_limit_allows_twenty_max_size_photos(self):
        self.assertEqual(settings.MAX_PHOTO_SIZE_MB, 25)
        self.assertGreaterEqual(settings.DATA_UPLOAD_MAX_MEMORY_SIZE, 520 * 1024 * 1024)

    @override_settings(MAX_PHOTO_SIZE_MB=1)
    def test_per_file_photo_limit_is_enforced(self):
        oversized = SimpleUploadedFile(
            "oversized.png", b"x" * (1024 * 1024 + 1), content_type="image/png"
        )
        form = AnimalForm(
            data=self.animal_form_data(),
            files=MultiValueDict({"photos": [oversized]}),
            instance=self.available,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("oversized.png is larger than 1 MiB.", form.errors["photos"])

    def test_volunteer_submission_photos_are_converted_and_original_retained(self):
        self.login(self.volunteer)
        upload = SimpleUploadedFile(
            "volunteer.png", PNG_BYTES, content_type="image/png"
        )
        response = self.client.post(
            reverse("submit_update", args=[self.available.pk]),
            {"observations": "New photo", "photos": upload},
        )
        self.assertEqual(response.status_code, 302)
        self.finalize_latest_batch(self.volunteer)
        photo = SubmissionPhoto.objects.get(submission__user=self.volunteer)
        self.assertEqual(photo.original_filename, "volunteer.png")
        self.assertTrue(photo.original_image.name.endswith(".png"))
        self.assertTrue(photo.image.name.endswith(".jpg"))

    def test_volunteer_contributions_hide_staff_review_details(self):
        approved = Submission.objects.create(
            animal=self.available,
            user=self.volunteer,
            observations="Friendly",
            status="Accepted",
        )
        rejected = Submission.objects.create(
            animal=self.hidden,
            user=self.volunteer,
            observations="Old note",
            status="Rejected",
            rejection_reason="Please add more detail",
        )
        other = User.objects.create_user(
            username="other@test.com",
            email="other@test.com",
            password="Trail123!",
            full_name="Other Volunteer",
            phone="5555550199",
            role="Volunteer",
        )
        Submission.objects.create(
            animal=self.available,
            user=other,
            observations="Must remain private to its submitter",
        )
        self.login(self.volunteer)
        pending_page = self.client.get(reverse("submissions"))
        self.assertContains(pending_page, "My contributions")
        self.assertNotContains(pending_page, 'aria-label="Submission status"')
        self.assertNotContains(pending_page, "Must remain private")
        approved_page = self.client.get(reverse("submissions"), {"status": "Approved"})
        self.assertContains(approved_page, approved.observations)
        rejected_page = self.client.get(reverse("submissions"), {"status": "Rejected"})
        self.assertContains(rejected_page, rejected.observations)
        self.assertNotContains(rejected_page, rejected.rejection_reason)
        self.assertNotContains(rejected_page, "Reviewed by")

    def test_volunteer_upload_has_editor_progress_and_capacity_guidance(self):
        self.login(self.volunteer)
        page = self.client.get(reverse("submit_update", args=[self.available.pk]))
        self.assertContains(page, "data-photo-editor")
        self.assertContains(page, "data-file-selection-message")
        self.assertContains(page, "data-upload-progress")
        self.assertContains(page, "up to 20 candidate photos")
        self.assertContains(page, "Submissions do not reserve bank space")

    def test_staff_photo_queue_is_separate_from_suggestion_queue(self):
        sub = Submission.objects.create(
            animal=self.available, user=self.volunteer, observations="A suggestion"
        )
        candidate = store_cropped_photo(
            SubmissionPhoto(submission=sub), PNG_BYTES, "candidate.png"
        )
        self.login(self.employee)
        suggestions = self.client.get(reverse("submissions"))
        self.assertContains(suggestions, "A suggestion")
        self.assertNotContains(suggestions, candidate.image.url)
        photos = self.client.get(reverse("submissions"), {"kind": "photos"})
        self.assertContains(photos, candidate.image.url)
        self.assertContains(photos, "Approve selected into bank")
        self.assertNotContains(photos, "Current official gallery")

    def test_photo_approval_rechecks_bank_capacity_and_selected_subset(self):
        for n in range(17):
            AnimalPhoto.objects.create(
                animal=self.available, external_url=f"https://example.com/{n}.jpg"
            )
        sub = Submission.objects.create(
            animal=self.available,
            user=self.volunteer,
            observations="Suggestions stay pending",
        )
        candidates = [
            store_cropped_photo(
                SubmissionPhoto(submission=sub), PNG_BYTES, f"candidate{n}.png"
            )
            for n in range(2)
        ]
        self.login(self.employee)
        response = self.client.post(
            reverse("review_photos"),
            {"action": "approve", "photo": [p.pk for p in candidates]},
            follow=True,
        )
        self.assertContains(response, "bank would exceed 20 photos")
        self.assertEqual(self.available.photos.count(), 19)
        self.client.post(
            reverse("review_photos"), {"action": "approve", "photo": [candidates[0].pk]}
        )
        self.assertEqual(self.available.photos.count(), 20)
        candidates[0].refresh_from_db()
        candidates[1].refresh_from_db()
        sub.refresh_from_db()
        self.assertEqual(candidates[0].status, "Approved")
        self.assertEqual(candidates[1].status, "Pending")
        self.assertEqual(sub.status, "Pending")

    def test_suggestion_remains_pending_until_editor_saves(self):
        sub = Submission.objects.create(
            animal=self.available,
            user=self.volunteer,
            observations="Calm during brushing",
        )
        self.login(self.employee)
        url = reverse("animal_edit_suggestion", args=[self.available.pk, sub.pk])
        self.assertContains(self.client.get(reverse("submissions")), url)
        mismatched = reverse("animal_edit_suggestion", args=[self.hidden.pk, sub.pk])
        self.assertEqual(self.client.get(mismatched).status_code, 404)
        page = self.client.get(url)
        self.assertContains(page, "Calm during brushing")
        self.assertEqual(Submission.objects.get(pk=sub.pk).status, "Pending")
        invalid = self.client.post(url, self.animal_form_data(name=""))
        self.assertContains(invalid, "Calm during brushing")
        self.assertEqual(Submission.objects.get(pk=sub.pk).status, "Pending")
        response = self.client.post(
            url, self.animal_form_data(behavior_notes="Staff-assessed behavior")
        )
        self.assertEqual(response.status_code, 302)
        sub.refresh_from_db()
        self.available.refresh_from_db()
        self.assertEqual(sub.status, "Accepted")
        self.assertEqual(sub.reviewed_by, self.employee)
        self.assertEqual(self.available.behavior_notes, "Staff-assessed behavior")
        stale = self.client.post(url, self.animal_form_data(name="Second review"))
        self.assertContains(stale, "This suggestion has already been reviewed.")
        self.available.refresh_from_db()
        self.assertNotEqual(self.available.name, "Second review")

    def test_reverse_proxy_prefix(self):
        from config.wsgi import application
        from django.db import connection
        from django.test.client import RequestFactory
        from django.urls import set_script_prefix

        environ = (
            RequestFactory().get("/", HTTP_X_FORWARDED_PREFIX="/tail-trails").environ
        )
        headers = {}

        def start_response(status, response_headers):
            headers["status"] = status

        # The direct WSGI call emits request signals outside Django's test client.
        # Keep them from closing this TestCase's database transaction.
        try:
            with patch.object(connection, "close_if_unusable_or_obsolete"):
                response = application(environ, start_response)
                try:
                    body = b"".join(response).decode()
                finally:
                    response.close()
        finally:
            set_script_prefix("/")
        self.assertTrue(headers["status"].startswith("200"))
        self.assertIn('href="/tail-trails/animals"', body)

    def test_health(self):
        health = self.client.get(reverse("healthz")).json()
        self.assertEqual(health["status"], "ok")
        self.assertEqual(
            settings.APP_VERSION, (settings.BASE_DIR / "VERSION").read_text().strip()
        )
        self.assertEqual(health["version"], settings.APP_VERSION)

    def test_version_file_is_the_only_runtime_version_source(self):
        compose = (settings.BASE_DIR / "docker-compose.yml").read_text()
        dockerfile = (settings.BASE_DIR / "Dockerfile").read_text()
        environment_example = (settings.BASE_DIR / ".env.example").read_text()
        self.assertNotIn("APP_VERSION", compose)
        self.assertNotIn("APP_VERSION", dockerfile)
        self.assertNotIn("APP_VERSION", environment_example)

    def test_asgi_runtime_and_dependencies_are_release_locked(self):
        dockerfile = (settings.BASE_DIR / "Dockerfile").read_text()
        policy = (settings.BASE_DIR / "requirements.in").read_text()
        lock = (settings.BASE_DIR / "requirements.lock").read_text()
        self.assertIn("FROM python:3.14.10-slim", dockerfile)
        self.assertIn("--require-hashes -r requirements.lock", dockerfile)
        self.assertIn("uvicorn config.asgi:application", dockerfile)
        self.assertNotIn("gunicorn", dockerfile.lower())
        self.assertIn("Django~=5.2.0", policy)
        self.assertIn("django==5.2.19", lock)
        self.assertIn("uvicorn==0.54.0", lock)
        self.assertIn("pillow-heif>=1.8,<2", policy)
        self.assertIn("pillow-heif==1.8.1", lock)
        self.assertIn("--hash=sha256:", lock)
        self.assertEqual(settings.ASGI_APPLICATION, "config.asgi.application")

    @override_settings(UPLOAD_CHUNK_SIZE_MB=6)
    def test_system_information_is_admin_only_and_reports_operations(self):
        self.login(self.admin)
        page = self.client.get(reverse("system_information"))
        self.assertContains(page, "Resumable, SHA-256 verified chunks")
        self.assertContains(page, "6 MiB")
        self.assertContains(page, "20 photos per animal")
        self.assertContains(page, "5 published photos per animal")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, settings.APP_VERSION)
        self.assertContains(page, "Connected")
        self.assertContains(page, "Latest migration")
        self.assertContains(page, "Upload storage")
        self.assertContains(page, "Free")
        self.assertContains(page, "Server usage")
        self.assertContains(page, "Process resident memory")
        self.assertContains(page, "Logical CPUs")
        self.assertContains(page, "Swap space")
        self.assertContains(page, "Swap source")
        self.assertContains(page, "container-visible snapshots")
        self.assertEqual(page.context["refresh_interval"], 5)
        self.assertContains(page, "data-system-refresh-form")
        self.assertContains(page, 'value="5" selected')
        self.assertEqual(
            self.client.get(reverse("system_information"), {"refresh": "2"}).context[
                "refresh_interval"
            ],
            2,
        )
        self.assertEqual(
            self.client.get(
                reverse("system_information"), {"refresh": "invalid"}
            ).context["refresh_interval"],
            5,
        )
        self.client.force_login(self.employee)
        self.assertEqual(
            self.client.get(reverse("system_information")).status_code, 403
        )

    def test_system_information_uses_iec_binary_units(self):
        self.assertEqual(format_bytes(1024), "1.0 KiB")
        self.assertEqual(format_bytes(1024**2), "1.0 MiB")
        self.assertEqual(format_bytes(1024**3), "1.0 GiB")
        self.assertEqual(format_bytes(1024**4), "1.0 TiB")
        self.login(self.admin)
        page = self.client.get(reverse("system_information"))
        self.assertContains(page, "25 MiB")
        self.assertContains(page, "520 MiB")

    def test_system_progress_values_use_html_decimal_format(self):
        self.login(self.admin)
        snapshot = {
            "storage": {"percent": 12.5},
            "server": {
                "memory": {"percent": 37.5},
                "swap": {"enabled": True, "percent": 50.5},
            },
        }
        with override("de"), patch("shelter.views.system_snapshot", return_value=snapshot):
            page = self.client.get(reverse("system_information"))
        for percent in (12.5, 37.5, 50.5):
            with self.subTest(percent=percent):
                self.assertContains(page, f'<progress max="100" value="{percent}">')

    def test_system_information_uses_an_admin_only_sse_stream(self):
        self.login(self.admin)
        with patch(
            "shelter.views._system_snapshot_html",
            return_value="<section>updated</section>",
        ):
            stream = self.client.get(
                reverse("system_information_stream"), {"refresh": "2"}
            )
            self.assertEqual(stream.status_code, 200)
            self.assertEqual(stream["Content-Type"], "text/event-stream")
            self.assertEqual(stream["Cache-Control"], "no-cache, no-transform")
            self.assertEqual(stream["X-Accel-Buffering"], "no")

            async def first_event():
                iterator = stream.streaming_content.__aiter__()
                try:
                    return await anext(iterator)
                finally:
                    await iterator.aclose()

            event = async_to_sync(first_event)().decode()
            self.assertIn("event: snapshot", event)
            self.assertIn("<section>updated</section>", event)

        javascript = (settings.BASE_DIR / "static" / "app.js").read_text()
        self.assertIn("new EventSource", javascript)
        self.assertNotIn(
            "window.location.reload()", javascript.split("const systemRefreshForm =")[1]
        )

        self.client.force_login(self.employee)
        self.assertEqual(
            self.client.get(reverse("system_information_stream")).status_code, 403
        )
        self.client.logout()
        self.assertEqual(
            self.client.get(reverse("system_information_stream")).status_code, 401
        )

    def test_git_workflow_is_separate_and_linked(self):
        readme = (settings.BASE_DIR / "README.md").read_text()
        workflow = (settings.BASE_DIR / "GIT_WORKFLOW.md").read_text()
        self.assertIn("GIT_WORKFLOW.md", readme)
        self.assertIn("git archive", workflow)
        self.assertIn("$(cat VERSION)", workflow)

    def test_compose_publishes_only_on_ipv4_and_ipv6_loopback(self):
        compose = (settings.BASE_DIR / "docker-compose.yml").read_text()
        self.assertIn('"127.0.0.1:${TAILTRAILS_PORT:-8000}:8000"', compose)
        self.assertIn('"[::1]:${TAILTRAILS_PORT:-8000}:8000"', compose)
        self.assertNotIn('- "${TAILTRAILS_PORT:-8000}:8000"', compose)

    def test_cleanup_service_defaults_to_hourly_configurable_minutes(self):
        compose = (settings.BASE_DIR / "docker-compose.yml").read_text()
        environment_example = (settings.BASE_DIR / ".env.example").read_text()
        self.assertIn("PHOTO_BATCH_TTL_MINUTES=30", environment_example)
        self.assertIn("PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES=60", environment_example)
        self.assertIn(
            'command: ["python", "manage.py", "run_photo_batch_cleanup"]', compose
        )
        self.assertIn(
            "PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES: ${PHOTO_BATCH_CLEANUP_INTERVAL_MINUTES:-60}",
            compose,
        )

    def test_compose_allows_graceful_shutdown_before_forcing_stop(self):
        compose = (settings.BASE_DIR / "docker-compose.yml").read_text()
        dockerfile = (settings.BASE_DIR / "Dockerfile").read_text()
        self.assertEqual(compose.count("stop_grace_period: 90s"), 3)
        self.assertIn("&& exec uvicorn", dockerfile)
        self.assertIn("--timeout-graceful-shutdown 60", dockerfile)

    def test_reverse_proxy_examples_use_the_https_subdomain_layout(self):
        nginx = (settings.BASE_DIR / "nginx.example.conf").read_text()
        apache = (settings.BASE_DIR / "apache.example.conf").read_text()
        for configuration in (nginx, apache):
            self.assertIn("tailtrails.exampleshelter.com", configuration)
            self.assertIn("exampleshelter.com/fullchain.pem", configuration)
            self.assertIn("exampleshelter.com/privkey.pem", configuration)
            self.assertIn("Strict-Transport-Security", configuration)
            self.assertIn("127.0.0.1:8000", configuration)
        self.assertIn("return 301 https://$host$request_uri", nginx)
        self.assertIn("client_max_body_size 520m", nginx)
        self.assertIn("proxy_buffering off", nginx)
        self.assertNotIn("X-Forwarded-Prefix", nginx)
        self.assertIn("<VirtualHost *:80>", apache)
        self.assertIn(
            "RewriteRule ^ https://tailtrails.exampleshelter.com%{REQUEST_URI}", apache
        )
        self.assertIn("<VirtualHost *:443>", apache)
