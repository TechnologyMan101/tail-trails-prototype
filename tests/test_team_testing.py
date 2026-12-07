"""Regression coverage for team acceptance workflows and role boundaries."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import io
import tempfile
from PIL import Image
from .editor_client import EditorTestCase

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from shelter.animal_options import BREEDS
from shelter.forms import (
    AccountForm,
    AnimalForm,
    UserManageForm,
    SubmissionForm,
    VolunteerHourForm,
)
from shelter.images import store_cropped_photo
from shelter.models import (
    Animal,
    AnimalChange,
    Submission,
    SubmissionPhoto,
    User,
    VolunteerHour,
    Organization,
    PhotoUploadBatch,
)
from . import test_django_app as fixtures


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())

class TeamTestingTests(EditorTestCase):
    def test_sidebar_uses_decorative_svg_icons_for_each_role(self):
        for user, count in ((self.admin, 8), (self.employee, 5), (self.volunteer, 4)):
            with self.subTest(user=user):
                self.client.force_login(user)
                page = self.client.get(reverse("animals"))
                self.assertContains(page, '<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"', count=count)
                home = self.client.get(reverse("home"))
                self.assertRegex(home.content.decode(), r'<a class="nav-link"\s+aria-current="page"\s+href="/">')

    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    animal_form_data = fixtures.TailTrailsTests.animal_form_data

    def test_context_sections_group_fields_once_and_retain_error_state(self):
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("animal_new"),
            self.animal_form_data(
                name="",
                held_at="Foster Home",
                foster_email="bad-email",
                foster_phone="6195550100",
                spay_status="Nursing",
                litter_size="3",
            ),
        )
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertIn("foster_email", form.errors)
        groups = {group["key"]: group for group in form.placement_groups}
        self.assertTrue(groups["foster"]["active"])
        self.assertFalse(groups["kennel"]["active"])
        self.assertTrue(form.litter_group["active"])
        self.assertEqual(
            [field.name for field in groups["foster"]["fields"]],
            ["foster_caregiver", "foster_phone", "foster_email"],
        )
        for name in (
            "held_at",
            "placed_date",
            "kennel_location",
            "kennel_id",
            "foster_caregiver",
            "foster_phone",
            "foster_email",
            "litter_size",
            "litter_dob",
            "litter_weaning_date",
        ):
            self.assertContains(response, f'name="{name}"', count=1)
        self.assertNotContains(response, 'name="foster_address"')
        self.assertContains(
            response, 'data-animal-section="foster" aria-labelledby="foster-heading">'
        )
        self.assertContains(
            response,
            'data-animal-section="kennel" aria-labelledby="kennel-heading" hidden>',
        )

    def test_nursing_saves_with_optional_dates_and_validates_date_order(self):
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("animal_new"),
            self.animal_form_data(
                name="Nursing parent", spay_status="Nursing", litter_size="4"
            ),
        )
        self.assertEqual(response.status_code, 302)
        animal = Animal.objects.get(name="Nursing parent")
        self.assertIsNone(animal.litter_dob)
        self.assertIsNone(animal.litter_weaning_date)
        data = self.animal_form_data(
            name="Nursing parent",
            spay_status="Nursing",
            litter_size="4",
            litter_dob="2026-10-01",
            litter_weaning_date="2026-11-20",
        )
        self.assertEqual(
            self.client.post(
                reverse("animal_edit", args=[animal.pk]), data
            ).status_code,
            302,
        )
        animal.refresh_from_db()
        self.assertEqual(animal.litter_weaning_date, date(2026, 11, 20))
        data["litter_weaning_date"] = "2026-09-30"
        invalid = self.client.post(reverse("animal_edit", args=[animal.pk]), data)
        self.assertEqual(invalid.status_code, 200)
        self.assertIn("litter_weaning_date", invalid.context["form"].errors)
        animal.refresh_from_db()
        self.assertEqual(animal.litter_weaning_date, date(2026, 11, 20))

    def test_optional_dates_are_validated_only_for_active_litter_section(self):
        ignored = AnimalForm(
            self.animal_form_data(litter_dob="invalid", litter_weaning_date="invalid"),
            user=self.employee,
        )
        self.assertTrue(ignored.is_valid(), ignored.errors)
        self.assertIsNone(ignored.cleaned_data["litter_weaning_date"])
        active = AnimalForm(
            self.animal_form_data(
                spay_status="Nursing", litter_size="2", litter_weaning_date="invalid"
            ),
            user=self.employee,
        )
        self.assertFalse(active.is_valid())
        self.assertIn("litter_weaning_date", active.errors)
        weaning_only = AnimalForm(
            self.animal_form_data(
                spay_status="Nursing", litter_size="2", litter_weaning_date="2026-12-10"
            ),
            user=self.employee,
        )
        self.assertTrue(weaning_only.is_valid(), weaning_only.errors)

    def test_profile_groups_show_optional_dates_and_staff_only_contacts(self):
        Animal.objects.filter(pk=self.available.pk).update(
            held_at="Foster Home",
            foster_caregiver="Private Foster",
            foster_phone="6195550199",
            foster_email="private@example.test",
            spay_status="Nursing",
            litter_size=3,
        )
        url = reverse("animal_profile", args=[self.available.pk])
        public = self.client.get(url)
        self.assertContains(public, 'id="profile-litter-heading"')
        self.assertContains(public, "Estimated weaning date")
        self.assertNotContains(public, "private@example.test")
        self.assertNotContains(public, 'id="profile-foster-heading"')
        self.client.force_login(self.employee)
        staff = self.client.get(url)
        self.assertContains(staff, 'id="profile-foster-heading"')
        self.assertContains(staff, "private@example.test")
        self.assertNotContains(staff, 'id="profile-kennel-heading"')

    def clone(self, index, **changes):
        values = {
            f.attname: getattr(self.available, f.attname)
            for f in Animal._meta.concrete_fields
            if f.name not in {"id", "created_at", "updated_at"}
        }
        values.update(animal_id=f"TT-{3000 + index}", name=f"Milo {index:02d}")
        values.update(changes)
        return Animal.objects.create(**values)

    def test_profile_sensitive_values_and_history_are_staff_only(self):
        Animal.objects.filter(pk=self.available.pk).update(
            general_notes="STAFF-PRIVATE"
        )
        url = reverse("animal_profile", args=[self.available.pk])
        self.assertNotContains(self.client.get(url), "STAFF-PRIVATE")
        self.client.force_login(self.volunteer)
        self.assertNotContains(self.client.get(url), "STAFF-PRIVATE")
        self.assertEqual(
            self.client.get(
                reverse("animal_history", args=[self.available.pk])
            ).status_code,
            403,
        )
        self.client.force_login(self.employee)
        self.assertContains(self.client.get(url), "STAFF-PRIVATE")
        Animal.objects.filter(pk=self.available.pk).update(
            status="Deceased",
            deceased_at=timezone.now(),
            deceased_by=self.admin,
            deceased_reason="DECEASED-PRIVATE",
        )
        self.client.force_login(self.volunteer)
        page = self.client.get(url)
        self.assertNotContains(page, "DECEASED-PRIVATE")
        self.assertNotContains(page, self.admin.full_name)
        self.client.force_login(self.employee)
        self.assertContains(self.client.get(url), "DECEASED-PRIVATE")

    def test_profile_edits_record_read_only_history(self):
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("animal_edit", args=[self.available.pk]),
            self.animal_form_data(name="New name"),
        )
        self.assertEqual(response.status_code, 302)
        entry = AnimalChange.objects.get(
            animal=self.available, action="Profile updated"
        )
        self.assertEqual(entry.actor, self.employee)
        self.assertTrue(
            any(
                d["field"] == "Name"
                and d["before"] == "Milo"
                and d["after"] == "New name"
                for d in entry.details
            )
        )
        url = reverse("animal_history", args=[self.available.pk])
        self.assertContains(self.client.get(url), "New name")
        self.assertEqual(self.client.post(url, {"action": "delete"}).status_code, 405)
        self.assertEqual(AnimalChange.objects.filter(pk=entry.pk).count(), 1)

    def test_bank_deletion_removes_contribution_bytes_and_shows_placeholder(self):
        sub = Submission.objects.create(
            animal=self.available, user=self.volunteer, observations="Look"
        )
        photo = store_cropped_photo(
            SubmissionPhoto(submission=sub), fixtures.PNG_BYTES, "deleted.png"
        )
        web, original = Path(photo.image.path), Path(photo.original_image.path)
        url = photo.image.url
        self.client.force_login(self.employee)
        self.client.post(
            reverse("review_photos"), {"action": "approve", "photo": [photo.pk]}
        )
        bank = self.available.photos.get(source_photo=photo)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("animal_edit", args=[self.available.pk]),
                self.animal_form_data(remove_photo=[bank.pk]),
            )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(web.exists())
        self.assertFalse(original.exists())
        photo.refresh_from_db()
        self.assertFalse(photo.image)
        self.assertFalse(photo.original_image)
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(url).status_code, 404)
        page = self.client.get(reverse("contribution_detail", args=[sub.pk]))
        self.assertContains(page, "Image no longer available")
        self.assertNotContains(page, "Approved")

    def test_other_volunteer_cannot_fetch_candidate_image(self):
        sub = Submission.objects.create(animal=self.available, user=self.volunteer)
        photo = store_cropped_photo(
            SubmissionPhoto(submission=sub), fixtures.PNG_BYTES, "private.png"
        )
        outsider = User.objects.create_user(
            username="outside", email="outside@test.com", role="Volunteer"
        )
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(photo.image.url).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(photo.image.url).status_code, 200)

    def test_media_path_normalization_cannot_bypass_original_protection(self):
        sub = Submission.objects.create(animal=self.available, user=self.volunteer)
        photo = store_cropped_photo(
            SubmissionPhoto(submission=sub), fixtures.PNG_BYTES, "protected.png"
        )
        for url in (
            "/media/branding/../" + photo.original_image.name,
            "/media/branding/%2e%2e/" + photo.original_image.name,
        ):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_staff_queue_filters_by_animal_and_scopes_counts(self):
        first = Submission.objects.create(
            animal=self.available, user=self.volunteer, observations="FIRST-QUEUE"
        )
        Submission.objects.create(
            animal=self.hidden, user=self.volunteer, observations="OTHER-QUEUE"
        )
        self.client.force_login(self.employee)
        response = self.client.get(
            reverse("submissions"), {"animal": self.available.pk}
        )
        self.assertEqual(list(response.context["submissions"]), [first])
        self.assertEqual(response.context["counts"]["Pending"], 1)
        self.assertNotContains(response, "OTHER-QUEUE")

    def test_volunteer_checkbox_groups_accept_multiple_known_choices(self):
        valid = SubmissionForm(
            {"temperament": ["Friendly", "Shy"], "good_with": ["Dogs", "Children"]}
        )
        self.assertTrue(valid.is_valid(), valid.errors)
        self.assertEqual(valid.cleaned_data["temperament"], "Friendly, Shy")
        for field in ("temperament", "good_with"):
            known = "Friendly" if field == "temperament" else "Dogs"
            invalid = SubmissionForm({field: ["Unknown", known]})
            self.assertFalse(invalid.is_valid())
            self.assertIn(field, invalid.errors)
        self.assertFalse(SubmissionForm({"temperament": ["Unknown"]}).is_valid())

    def test_age_size_color_and_spay_filters_and_public_scope(self):
        Animal.objects.filter(pk=self.available.pk).update(
            weight=Decimal("10"), color="Tan, White", age=8, age_unit="Weeks"
        )
        params = {
            "age_min": "0",
            "age_max": "1",
            "size": "Small",
            "color": "White",
            "spay_status": "Spayed/Neutered",
        }
        page = self.client.get(reverse("animals"), params)
        self.assertEqual([a.pk for a in page.context["animals"]], [self.available.pk])
        bad = self.client.get(reverse("animals"), {"age_min": 5, "age_max": 1})
        self.assertContains(bad, "Minimum age must not exceed maximum age.")
        self.assertEqual(list(bad.context["animals"]), [])
        public = self.client.get(
            reverse("animals"),
            {
                "status": "Not Available",
                "held_at": "Foster Home",
                "include_archived": "1",
            },
        )
        self.assertEqual([a.pk for a in public.context["animals"]], [self.available.pk])
        self.assertNotContains(public, '<select name="held_at"')
        self.client.force_login(self.employee)
        self.assertContains(self.client.get(reverse("animals")), 'name="held_at"')

    def test_pagination_row_toggle_and_profile_result_navigation_preserve_query(self):
        for index in range(14):
            self.clone(index)
        params = {"species": "Dog", "sort": "name_asc", "view": "rows", "page": "2"}
        page = self.client.get(reverse("animals"), params)
        self.assertEqual(page.context["page_obj"].paginator.count, 15)
        self.assertEqual(len(page.context["animals"]), 3)
        self.assertContains(page, "animal-results-table")
        self.assertContains(page, '<strong class="results-count">15 animals</strong>', html=True)
        self.assertRegex(
            page.content.decode(),
            r'<div class="results-layout">\s*<strong[^>]*>15 animals</strong>\s*<div class="view-switch"',
        )
        self.assertContains(page, 'id="animal-results"')
        self.assertContains(page, 'page=1#animal-results')
        current = page.context["animals"][0]
        profile = self.client.get(reverse("animal_profile", args=[current.pk]), params)
        self.assertEqual(profile.context["result_position"], 13)
        self.assertEqual(profile.context["result_total"], 15)
        self.assertContains(profile, "Previous Animal")
        self.assertContains(profile, "Next Animal")
        self.assertContains(profile, "view=rows")
        self.assertContains(profile, "page=2")

    def test_removed_species_breed_and_hairless_choice(self):
        self.assertNotIn("Rabbit", dict(Animal.SPECIES))
        self.assertNotIn("American Shorthair", BREEDS["Cat"])
        self.assertIn("Hairless", dict(Animal._meta.get_field("coat_length").choices))
        self.assertContains(self.client.get(reverse("animals")), "♂")

    def test_user_editor_is_a_separate_admin_page(self):
        listing = reverse("users")
        add = reverse("user_new")
        edit = reverse("user_edit", args=[self.volunteer.pk])
        for role in (self.employee, self.volunteer):
            self.client.force_login(role)
            self.assertEqual(self.client.get(add).status_code, 403)
            self.assertEqual(self.client.post(edit, {}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(listing), "data-user-editor")
        self.assertContains(self.client.get(listing), f'href="{add}"')
        for url in (add, edit):
            page = self.client.get(f"{url}?q=Volunteer")
            self.assertContains(page, "data-user-editor")
            self.assertNotContains(page, "user-search-query")
            self.assertContains(page, f'href="{listing}?q=Volunteer#user-results"')
        for params in ({"edit": self.volunteer.pk}, {"new": "1"}):
            page = self.client.get(listing, params)
            self.assertTemplateUsed(page, "users.html")
            self.assertNotContains(page, "data-user-editor")
        self.assertEqual(self.client.post(listing, {}).status_code, 405)

    def test_user_search_filter_sort_and_pagination(self):
        self.client.force_login(self.admin)
        for i in range(23):
            User.objects.create(
                username=f"list-{i}",
                email=f"u{i}@test.com",
                full_name=f"List Person {i:02d}",
                phone="6195550199",
                role="Volunteer",
                is_active=i != 22,
            )
        params = {
            "q": "List Person",
            "role": "Volunteer",
            "status": "active",
            "sort": "-name",
            "page": "2",
        }
        page = self.client.get(reverse("users"), params)
        self.assertEqual(page.context["page_obj"].paginator.count, 22)
        self.assertEqual(len(page.context["users"]), 2)
        self.assertContains(page, "List Person 01")
        self.assertContains(page, "Page 2 of 2 · 22 users")
        self.assertContains(self.client.get(reverse("users"), {"q": "List Person 01"}), "1 user")
        self.assertNotContains(page, "List Person 22")

    def test_sortable_tables_mark_only_the_current_sort_direction(self):
        self.client.force_login(self.admin)
        for route, params, sorts in (
            ("volunteer_hours", {}, ("hours", "-hours", "invalid")),
            ("users", {}, ("email", "-email", "invalid")),
            ("animals", {"view": "rows"}, ("name_asc", "name_desc", "invalid")),
        ):
            for sort, direction in zip(sorts, ("ascending", "descending", "ascending")):
                with self.subTest(route=route, sort=sort):
                    page = self.client.get(reverse(route), {**params, "sort": sort})
                    self.assertContains(page, 'aria-sort=', count=1)
                    self.assertContains(page, f'aria-sort="{direction}"')

    def test_self_deactivation_notice_offers_return_button(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("user_status", args=[self.admin.pk]))
        self.assertContains(page, "You cannot deactivate your own account.")
        self.assertContains(
            page,
            f'<a class="button ghost" href="{reverse("users")}#user-results">Back to Manage Users</a>',
            html=True,
        )
        self.assertNotContains(page, 'name="confirm"')

    def test_administrator_cannot_deactivate_own_account_from_user_editor(self):
        self.client.force_login(self.admin)
        url = reverse("user_edit", args=[self.admin.pk])
        page = self.client.get(url)
        self.assertTrue(page.context["form"].fields["is_active"].disabled)
        self.assertContains(page, "You cannot deactivate your own account.")
        response = self.client.post(
            url,
            {
                "full_name": "Updated Administrator",
                "email": self.admin.email,
                "phone": self.admin.phone,
                "role": self.admin.role,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.admin.full_name, "Updated Administrator")

    def test_account_edit_does_not_overwrite_admin_fields(self):
        self.client.force_login(self.volunteer)
        original_validation = AccountForm.is_valid

        def update_admin_fields(form):
            valid = original_validation(form)
            User.objects.filter(pk=self.volunteer.pk).update(
                is_active=False, role=User.Role.EMPLOYEE, manual_adjustment=12
            )
            return valid

        with patch.object(AccountForm, "is_valid", update_admin_fields):
            response = self.client.post(
                reverse("account"),
                {
                    "full_name": "Updated Volunteer",
                    "email": self.volunteer.email,
                    "phone": self.volunteer.phone,
                },
            )
        self.assertEqual(response.status_code, 302)
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.full_name, "Updated Volunteer")
        self.assertEqual(self.volunteer.role, User.Role.EMPLOYEE)
        self.assertEqual(self.volunteer.manual_adjustment, 12)
        self.assertFalse(self.volunteer.is_active)

    def test_animal_table_sort_headers_match_dropdown_and_row_order(self):
        self.client.force_login(self.admin)
        for key, label, ascending in (
            ("name", "Name", [self.hidden, self.available]),
            ("id", "Animal ID", [self.available, self.hidden]),
            ("age", "Age", [self.hidden, self.available]),
        ):
            for suffix, direction, other, expected in (
                ("asc", "ascending", "desc", ascending),
                ("desc", "descending", "asc", ascending[::-1]),
            ):
                sort = f"{key}_{suffix}"
                with self.subTest(sort=sort):
                    page = self.client.get(
                        reverse("animals"), {"view": "rows", "sort": sort, "page": 1}
                    )
                    self.assertContains(page, 'aria-sort=', count=1)
                    self.assertContains(page, f'value="{sort}" selected')
                    self.assertContains(page, 'data-search-sort-link=', count=3)
                    self.assertRegex(
                        page.content.decode(),
                        rf'<th scope="col" aria-sort="{direction}">\s*'
                        rf'<a href="\?view=rows&amp;sort={key}_{other}#animal-results" '
                        rf'data-search-sort-link="{key}">{label}',
                    )
                    self.assertEqual(list(page.context["animals"]), expected)

    def test_deactivation_requires_explicit_confirmation(self):
        self.client.force_login(self.admin)
        query = "role=Volunteer&sort=-name&page=1"
        url = reverse("user_status", args=[self.volunteer.pk]) + f"?{query}"
        return_url = f"{reverse('users')}?{query}#user-results"
        page = self.client.get(url)
        self.assertContains(page, 'name="confirm"')
        self.assertContains(page, 'name="action" value="deactivate"')
        self.assertContains(page, f'href="{return_url.replace("&", "&amp;")}"', count=2)
        self.client.post(url)
        self.volunteer.refresh_from_db()
        self.assertTrue(self.volunteer.is_active)
        self.client.post(url, {"confirm": "on"})
        self.volunteer.refresh_from_db()
        self.assertTrue(self.volunteer.is_active)
        for _ in range(2):
            response = self.client.post(url, {"confirm": "on", "action": "deactivate"})
            self.assertRedirects(response, return_url)
            self.volunteer.refresh_from_db()
            self.assertFalse(self.volunteer.is_active)
        self.assertContains(self.client.get(url), 'name="action" value="activate"')
        for _ in range(2):
            response = self.client.post(url, {"confirm": "on", "action": "activate"})
            self.assertRedirects(response, return_url)
            self.volunteer.refresh_from_db()
            self.assertTrue(self.volunteer.is_active)

    def test_new_account_password_confirmation_phone_and_composition(self):
        data = {
            "full_name": "New Person",
            "email": "person@test.com",
            "phone": "6195550100",
            "role": "Volunteer",
            "password": "Forest19!Keys",
            "confirm_password": "Forest19!Keys",
        }
        self.assertTrue(UserManageForm(data).is_valid())
        for phone in ("(619) 555-0100", "619-555-0100"):
            form = UserManageForm({**data, "phone": phone})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data["phone"], "6195550100")
        self.assertIn("(619) 555-0100", str(UserManageForm(data)["phone"]))
        for phone in ("123", "12345678901", "abcdefghij"):
            form = UserManageForm({**data, "phone": phone})
            self.assertFalse(form.is_valid())
            self.assertIn("phone", form.errors)
        form = UserManageForm({**data, "confirm_password": "wrong"})
        self.assertFalse(form.is_valid())
        self.assertIn("confirm_password", form.errors)
        for password in ("Forestgreen!", "Forestgreen19", "192837465!"):
            form = UserManageForm(
                {**data, "password": password, "confirm_password": password}
            )
            self.assertFalse(form.is_valid())
            self.assertIn("password", form.errors)
        account = AccountForm(
            {"full_name": "Person", "email": self.volunteer.email, "phone": "bad"},
            instance=self.volunteer,
        )
        self.assertFalse(account.is_valid())
        self.assertIn("phone", account.errors)

    def test_hours_find_by_id_last_activity_sort_and_fixed_activity_choices(self):
        VolunteerHour.objects.create(
            user=self.volunteer,
            activity_date=date(2026, 11, 20),
            hours="2.5",
            activity_type="Dog Walking",
        )
        self.client.force_login(self.employee)
        page = self.client.get(
            reverse("volunteer_hours"),
            {"q": self.volunteer.volunteer_id, "sort": "-hours"},
        )
        self.assertEqual(
            [v.pk for v in page.context["volunteers"]], [self.volunteer.pk]
        )
        self.assertContains(page, self.volunteer.volunteer_id)
        self.assertEqual(
            page.context["volunteers"][0].last_activity, date(2026, 11, 20)
        )
        self.assertEqual(page.context["volunteers"][0].hours_total, Decimal("2.5"))
        form = VolunteerHourForm(
            {
                "activity_date": date.today(),
                "hours": "1",
                "activity_type": "Unlisted activity",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("activity_type", form.errors)

    def test_logout_returns_to_login(self):
        self.client.force_login(self.volunteer)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))

    def test_svg_logo_rasterizes_and_rejects_active_or_external_content(self):
        self.client.force_login(self.admin)
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"><rect width="200" height="100" fill="red"/></svg>'
        response = self.client.post(
            reverse("organization"),
            {
                "name": "SVG Shelter",
                "primary_color": "#245C4A",
                "secondary_color": "#D47A45",
                "logo_upload": SimpleUploadedFile(
                    "logo.svg", svg, content_type="image/svg+xml"
                ),
            },
        )
        self.assertEqual(response.status_code, 302)
        org = Organization.current()
        self.assertTrue(org.logo.name.endswith(".png"))
        self.assertTrue(org.logo_original.name.endswith(".svg"))
        preview = self.client.get(reverse("branding_preview", args=["logo"]))
        self.assertEqual(preview.status_code, 200)
        with Image.open(io.BytesIO(preview.content)) as im:
            self.assertEqual(im.width / im.height, 2)
        for content in (
            b"<script>alert(1)</script>",
            b'<image href="https://example.com/secret"/>',
            b'<rect style="fill:url(https://example.com/paint)"/>',
        ):
            raw = (
                b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">'
                + content
                + b"</svg>"
            )
            preview = self.client.post(
                reverse("branding_preview", args=["logo"]),
                {
                    "image": SimpleUploadedFile(
                        "bad.svg", raw, content_type="image/svg+xml"
                    )
                },
            )
            self.assertEqual(preview.status_code, 400)

    def test_branding_preview_has_cards_and_cancel_without_sample_navigation(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("organization"))
        self.assertNotContains(page, "Sample navigation")
        self.assertContains(page, "Featured animals")
        self.assertTemplateUsed(page, "_animal_card.html")
        self.assertContains(page, "Expand preview")
        self.assertContains(page, "data-branding-cancel")

    def test_staff_crop_cancellation_keeps_saved_profile_with_clear_notice(self):
        self.client.force_login(self.employee)
        response = self.client.post(
            reverse("animal_new"),
            self.animal_form_data(
                name="Saved intake",
                photos=SimpleUploadedFile(
                    "intake.png", fixtures.PNG_BYTES, content_type="image/png"
                ),
            ),
        )
        self.assertEqual(response.status_code, 302)
        animal = Animal.objects.get(name="Saved intake")
        batch = PhotoUploadBatch.objects.get(animal=animal)
        crop = self.client.get(response["Location"])
        self.assertContains(crop, "profile is already saved")
        self.assertContains(crop, "discards only the uploaded photos")
        self.client.post(reverse("photo_batch_cancel", args=[batch.pk]))
        self.assertTrue(Animal.objects.filter(pk=animal.pk).exists())
        self.assertFalse(animal.photos.exists())
        self.assertFalse(PhotoUploadBatch.objects.filter(pk=batch.pk).exists())

    def test_volunteer_hours_list_paginates(self):
        self.client.force_login(self.employee)
        User.objects.bulk_create(
            [
                User(
                    username=f"hours-{i}",
                    email=f"hours{i}@test.com",
                    full_name=f"Volunteer {i:02d}",
                    phone="6195550100",
                    role="Volunteer",
                )
                for i in range(23)
            ]
        )
        page = self.client.get(reverse("volunteer_hours"), {"page": 2, "sort": "id"})
        self.assertEqual(page.context["page_obj"].paginator.count, 24)
        self.assertEqual(len(page.context["volunteers"]), 4)
        self.assertContains(page, "Page 2 of 2 · 24 volunteers")
