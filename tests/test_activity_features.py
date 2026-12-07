from datetime import date
from decimal import Decimal
import tempfile
from .editor_client import EditorTestCase

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from shelter.models import User, Animal, VolunteerHour, Installation


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())

class ActivityFeaturesTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        Installation.objects.create(mode="demo", completed_at=timezone.now())
        for name, role in [
            ("admin", "Administrator"),
            ("employee", "Employee"),
            ("volunteer", "Volunteer"),
        ]:
            setattr(
                cls,
                name,
                User.objects.create_user(
                    username=name,
                    email=f"{name}@test.com",
                    password="Trail123!",
                    full_name=name,
                    role=role,
                ),
            )
        cls.animal = Animal.objects.create(
            animal_id="TT-OPERATIONS",
            name="Test animal",
            age=1,
            age_unit="Years",
            species="Dog",
            breed="Mix",
            intake_date=date.today(),
            placed_date=date.today(),
            status="Not Available",
        )

    def user_data(self, **overrides):
        data = {
            "id": self.volunteer.pk,
            "full_name": "volunteer",
            "email": self.volunteer.email,
            "phone": "6195550100",
            "role": "Volunteer",
            "is_active": "on",
        }
        data.update(overrides)
        return data

    def activity(self, hours="5"):
        return VolunteerHour.objects.create(
            user=self.volunteer,
            activity_date=date.today(),
            hours=hours,
            activity_type="Dog Walking",
        )

    def test_total_replacement_and_new_activity_preserve_adjustment(self):
        self.activity("5")
        self.activity("3")
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.post(
                reverse("user_edit", args=[self.volunteer.pk]), self.user_data(total_volunteer_hours="20")
            ).status_code,
            302,
        )
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.manual_adjustment, Decimal("12"))
        self.assertEqual(self.volunteer.total_hours, Decimal("20"))
        self.assertEqual(self.volunteer.hour_entries.count(), 2)
        self.assertEqual(
            self.client.post(
                reverse("volunteer_hours"),
                {
                    "user_id": self.volunteer.pk,
                    "activity_date": date.today(),
                    "hours": "7",
                    "activity_type": "Dog Walking",
                },
            ).status_code,
            302,
        )
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.total_hours, Decimal("27"))
        self.assertEqual(self.volunteer.manual_adjustment, Decimal("12"))
        self.assertEqual(self.volunteer.hour_entries.count(), 3)

    def test_role_round_trip_hides_but_preserves_hours(self):
        self.activity()
        self.volunteer.manual_adjustment = Decimal("4")
        self.volunteer.save()
        self.client.force_login(self.admin)
        for role in ("Employee", "Administrator"):
            self.client.post(
                reverse("user_edit", args=[self.volunteer.pk]), self.user_data(role=role, total_volunteer_hours="0")
            )
            self.volunteer.refresh_from_db()
            self.assertEqual(self.volunteer.total_hours, Decimal("9"))
            self.assertEqual(self.volunteer.hour_entries.count(), 1)
            self.assertEqual(
                self.client.get(
                    reverse("volunteer_hours") + f"?user_id={self.volunteer.pk}"
                ).status_code,
                404,
            )
            self.client.force_login(self.volunteer)
            self.assertNotContains(
                self.client.get(reverse("account")), "Total volunteer hours"
            )
            self.client.force_login(self.admin)
        self.client.post(reverse("user_edit", args=[self.volunteer.pk]), self.user_data(role="Volunteer"))
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.total_hours, Decimal("9"))
        self.client.force_login(self.volunteer)
        self.assertContains(
            self.client.get(reverse("account")), "Total volunteer hours"
        )

    def test_account_heading_role_and_common_form_sections(self):
        for user in (self.admin, self.employee, self.volunteer):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                page = self.client.get(reverse("account"))
                self.assertContains(page, f'<span class="account-role-badge">Role: {user.role}</span>', html=True)
                self.assertContains(page, "Personal information")
                self.assertContains(page, "Change password")
                self.assertNotContains(page, "Assigned role")
                self.assertContains(page, "Save changes", count=1)

    def test_volunteer_account_links_to_activities_and_shows_adjustment(self):
        self.volunteer.manual_adjustment = Decimal("-2.50")
        self.volunteer.save(update_fields=["manual_adjustment"])
        self.client.force_login(self.volunteer)
        page = self.client.get(reverse("account"))
        self.assertContains(page, "Manual adjustment: -2.50 hours")
        self.assertContains(page, f'class="text-link" href="{reverse("my_activities")}"')
        self.assertRegex(
            page.content.decode(),
            r'(?s)<section class="form-section account-hours"[^>]*>.*?</section>\s*<form class="account-grid"',
        )
        self.client.force_login(self.employee)
        self.assertNotContains(self.client.get(reverse("account")), "Manual adjustment:")

    def test_activity_creation_requires_explicit_valid_volunteer(self):
        self.client.force_login(self.employee)
        url = reverse("volunteer_hours")
        data = {"activity_date": date.today(), "hours": "2", "activity_type": "Dog Walking"}
        self.assertEqual(self.client.post(f"{url}?user_id={self.volunteer.pk}", data).status_code, 400)
        for value in ("", "not-a-number", "9223372036854775808"):
            with self.subTest(value=value):
                self.assertEqual(self.client.post(url, {**data, "user_id": value}).status_code, 400)
        self.assertEqual(self.client.post(url, {**data, "user_id": self.employee.pk}).status_code, 404)
        self.assertEqual(self.client.get(url, {"user_id": "invalid"}).status_code, 404)
        self.assertFalse(VolunteerHour.objects.exists())

    def test_activity_edit_and_delete_are_unavailable_to_staff(self):
        entry = self.activity()
        url = reverse("volunteer_hours")
        for user in (self.admin, self.employee):
            with self.subTest(user=user):
                self.client.force_login(user)
                page = self.client.get(url, {"user_id": self.volunteer.pk, "edit": entry.pk})
                self.assertContains(page, "Add activity")
                self.assertContains(page, "1 entry")
                self.assertNotContains(page, "Edit activity")
                self.assertNotContains(page, 'name="hour_id"')
                self.assertEqual(self.client.post(url, {
                    "user_id": self.volunteer.pk, "hour_id": entry.pk,
                    "activity_date": date.today(), "hours": "9", "activity_type": "Dog Walking",
                }).status_code, 400)
                self.assertEqual(self.client.post(f"{url}/{entry.pk}/delete", {"confirm": "on"}).status_code, 404)
        entry.refresh_from_db()
        self.assertEqual(entry.hours, Decimal("5"))
        self.assertEqual(self.volunteer.hour_entries.count(), 1)

    def test_django_admin_activity_records_are_read_only(self):
        entry = self.activity()
        self.client.force_login(User.objects.create_superuser(
            username="activity-admin@test.com", email="activity-admin@test.com"
        ))
        change = reverse("admin:shelter_volunteerhour_change", args=[entry.pk])
        delete = reverse("admin:shelter_volunteerhour_delete", args=[entry.pk])
        self.assertEqual(self.client.get(change).status_code, 200)
        self.assertEqual(self.client.post(change, {"hours": "9"}).status_code, 403)
        self.assertEqual(self.client.post(delete, {"post": "yes"}).status_code, 403)
        entry.refresh_from_db()
        self.assertEqual(entry.hours, Decimal("5"))

    def test_animal_editor_offers_archive_not_deletion(self):
        self.client.force_login(self.admin)
        edit = self.client.get(reverse("animal_edit", args=[self.animal.pk]))
        self.assertContains(edit, "Archive this record")
        self.assertNotContains(edit, "Delete animal record")
        url = f"{reverse('animal_profile', args=[self.animal.pk])}/delete"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(
                url, {"confirm": "on", "password": "Trail123!"}
            ).status_code,
            404,
        )
        self.assertTrue(Animal.objects.filter(pk=self.animal.pk).exists())

    def test_my_activities_is_private_read_only_and_paginated(self):
        other = User.objects.create_user(username="other", email="other@test.com")
        VolunteerHour.objects.create(
            user=other, hours="8", activity_date=date.today(), notes="Another user's private log"
        )
        for i in range(21):
            entry = self.activity("1")
            entry.notes = f"Own activity {i:02d}"
            entry.save(update_fields=["notes"])
        self.volunteer.manual_adjustment = Decimal("-2")
        self.volunteer.save(update_fields=["manual_adjustment"])
        url = reverse("my_activities")
        self.assertEqual(self.client.get(url).status_code, 302)
        for user in (self.admin, self.employee):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.volunteer)
        page = self.client.get(url, {"user_id": other.pk})
        self.assertContains(page, "19.00 hours")
        self.assertContains(page, 'role="region" aria-label="Activity log table" tabindex="0"')
        self.assertContains(page, '<th scope="col" class="activity-notes">Notes</th>', html=True)
        self.assertContains(page, "Manual adjustment: -2.00 hours")
        self.assertContains(page, "Page 1 of 2 · 21 entries")
        self.assertNotContains(page, "Another user's private log")
        self.assertNotContains(page, "Own activity 00")
        self.assertNotContains(page, "Save activity")
        self.assertContains(self.client.get(url, {"activity_page": 2}), "Own activity 00")
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_both_logs_order_backdated_entries_by_activity_date(self):
        staff_url = reverse("volunteer_hours")
        self.client.force_login(self.employee)
        for activity_date, notes in (
            ("2026-11-20", "First entry on the newest date"),
            ("2026-11-20", "Second entry on the newest date"),
            ("2026-11-05", "Backdated entry added last"),
        ):
            response = self.client.post(staff_url, {
                "user_id": self.volunteer.pk,
                "activity_date": activity_date,
                "hours": "1",
                "activity_type": "Dog Walking",
                "notes": notes,
            })
            self.assertEqual(response.status_code, 302)

        for user, url in (
            (self.employee, staff_url),
            (self.admin, staff_url),
            (self.volunteer, reverse("my_activities")),
        ):
            with self.subTest(user=user):
                self.client.force_login(user)
                page = self.client.get(url)
                self.assertEqual(page.status_code, 200)
                self.assertEqual([entry.notes for entry in page.context["entries"]], [
                    "Second entry on the newest date",
                    "First entry on the newest date",
                    "Backdated entry added last",
                ])

    def test_staff_activity_pages_preserve_the_selected_volunteer(self):
        for _ in range(21):
            self.activity("1")
        self.client.force_login(self.employee)
        url = reverse("volunteer_hours")
        page = self.client.get(url)
        self.assertContains(page, "Page 1 of 2 · 21 entries")
        self.assertContains(page, f'?activity_page=2&amp;user_id={self.volunteer.pk}#activity-log')
        self.assertContains(page, 'role="region" aria-label="Activity log table" tabindex="0"')
        second = self.client.get(url, {"activity_page": 2, "user_id": self.volunteer.pk})
        self.assertEqual(len(second.context["entries"]), 1)
        self.assertContains(second, "Page 2 of 2 · 21 entries")

    def test_volunteer_search_suggestions_are_staff_only_and_match_list(self):
        url = reverse("volunteer_search_options")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(url).status_code, 403)
        for user in (self.employee, self.admin):
            self.client.force_login(user)
            for query in (self.volunteer.full_name, self.volunteer.volunteer_id):
                with self.subTest(user=user, query=query):
                    results = self.client.get(url, {"q": query}).json()["results"]
                    self.assertEqual([result["value"] for result in results], [self.volunteer.volunteer_id])
                    page = self.client.get(reverse("volunteer_hours"), {"q": query})
                    self.assertEqual(list(page.context["volunteers"]), [self.volunteer])
        self.assertEqual(self.client.get(url, {"q": self.employee.full_name}).json()["count"], 0)

    def test_django_admin_still_disallows_animal_deletion(self):
        superuser = User.objects.create_superuser(
            username="superuser@test.com", email="superuser@test.com"
        )
        self.client.force_login(superuser)
        url = reverse("admin:shelter_animal_delete", args=[self.animal.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertTrue(Animal.objects.filter(pk=self.animal.pk).exists())

    def test_out_of_range_activity_hours_rejected_on_add(self):
        first = self.activity("3")
        self.client.force_login(self.admin)
        for value in ("-1", "-0.01", "24.01", "25"):
            response = self.client.post(
                reverse("volunteer_hours"),
                {
                    "user_id": self.volunteer.pk,
                    "activity_date": date.today(),
                    "hours": value,
                    "activity_type": "Dog Walking",
                },
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn("hours", response.context["form"].errors)
            self.assertContains(response, 'aria-invalid="true"')
            self.assertContains(response, 'aria-describedby="id_hours_helptext id_hours_error"')
        first.refresh_from_db()
        self.assertEqual(first.hours, Decimal("3"))
        self.assertEqual(self.volunteer.hour_entries.count(), 1)

    def test_last_activity_sort_keeps_volunteers_without_entries_at_end(self):
        self.client.force_login(self.employee)
        earlier = User.objects.create_user(username="earlier", email="earlier@test.com", role="Volunteer")
        no_activity = User.objects.create_user(username="none", email="none@test.com", role="Volunteer")
        today = self.activity("3")
        VolunteerHour.objects.create(
            user=earlier, activity_date=date(2020, 1, 1), hours=1, activity_type="Dog Walking"
        )
        for sort, expected in (
            ("last", [earlier, today.user, no_activity]),
            ("-last", [today.user, earlier, no_activity]),
        ):
            with self.subTest(sort=sort):
                page = self.client.get(reverse("volunteer_hours"), {"sort": sort})
                self.assertEqual(list(page.context["volunteers"]), expected)

    def test_total_replacement_rejects_negative_input_but_keeps_signed_adjustment(self):
        self.activity("5")
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("user_edit", args=[self.volunteer.pk]), self.user_data(total_volunteer_hours="-1")
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("total_volunteer_hours", response.context["form"].errors)
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.total_hours, Decimal("5"))
        self.assertEqual(
            self.client.post(
                reverse("user_edit", args=[self.volunteer.pk]), self.user_data(total_volunteer_hours="2")
            ).status_code,
            302,
        )
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.manual_adjustment, Decimal("-3"))
        self.assertEqual(self.volunteer.total_hours, Decimal("2"))

    def test_activity_hour_boundaries_and_fraction_save_exactly(self):
        self.client.force_login(self.admin)
        url = reverse("volunteer_hours")
        page = self.client.get(url)
        self.assertContains(page, '<small class="field-help" id="id_hours_helptext">Enter 0 to 24 hours.</small>', html=True)
        self.assertContains(page, 'aria-describedby="id_hours_helptext"')
        for value in ("0.0", "0.01", "24.0"):
            with self.subTest(hours=value):
                response = self.client.post(
                    f"{url}?q=volunteer&sort=-hours&activity_page=2",
                    {
                        "user_id": self.volunteer.pk,
                        "activity_date": date.today(),
                        "hours": value,
                        "activity_type": "General Support",
                    },
                )
                self.assertRedirects(
                    response, f"{url}?q=volunteer&sort=-hours&user_id={self.volunteer.pk}#volunteer-hours-record"
                )
                self.assertTrue(self.volunteer.hour_entries.filter(hours=Decimal(value)).exists())
