"""One-time installer paths, access boundaries, atomicity and restart safety."""

from io import StringIO
from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError
from django.test import Client, TestCase
from django.urls import reverse
from shelter.installation import complete_demo_setup, setup_code
from shelter.models import (
    Animal,
    AnimalPhoto,
    Installation,
    Organization,
    Submission,
    User,
    VolunteerHour,
)


class SetupTests(TestCase):
    def unlock(self, client=None):
        client = client or self.client
        client.get(reverse("setup"))
        code = setup_code(Installation.current())
        response = client.post(reverse("setup"), {"code": code})
        self.assertEqual(response.status_code, 302)
        return code

    def choose_production(self):
        self.unlock()
        response = self.client.post(reverse("setup"), {"mode": "production"})
        self.assertEqual(response.status_code, 302)

    def admin_data(self, **overrides):
        data = {
            "full_name": "Shelter Administrator",
            "email": "owner@example.test",
            "phone": "6195550100",
            "password": "River!482Green",
            "confirm_password": "River!482Green",
        }
        data.update(overrides)
        return data

    def create_admin(self):
        self.choose_production()
        response = self.client.post(reverse("setup"), self.admin_data())
        self.assertEqual(response.status_code, 302)
        return User.objects.get()

    def test_initial_routes_require_setup_without_creating_demo_data(self):
        for name in ("home", "animals", "organization", "users"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response["Location"], reverse("setup"))
        self.assertEqual(self.client.get(reverse("healthz")).status_code, 200)
        self.assertFalse(User.objects.exists())
        self.assertFalse(Animal.objects.exists())
        self.assertFalse(Organization.objects.exists())

    def test_access_code_is_required_and_not_exposed_in_html(self):
        page = self.client.get(reverse("setup"))
        code = setup_code(Installation.current())
        self.assertNotContains(page, code)
        self.assertIn("no-store", page["Cache-Control"])
        denied = self.client.post(reverse("setup"), {"code": "0" * 64})
        self.assertContains(denied, "incorrect")
        self.assertFalse(User.objects.exists())
        forged = self.client.post(reverse("setup"), {"mode": "demo"})
        self.assertEqual(forged.status_code, 200)
        self.assertFalse(Installation.current().is_complete)
        self.assertFalse(User.objects.exists())
        self.unlock()
        self.assertContains(self.client.get(reverse("setup")), "Choose your instance")

    def test_setup_mode_post_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.get(reverse("setup"))
        response = client.post(
            reverse("setup"), {"code": setup_code(Installation.current())}
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.exists())

    def test_demo_choice_creates_the_existing_demo(self):
        self.unlock()
        response = self.client.post(reverse("setup"), {"mode": "demo"})
        self.assertRedirects(response, reverse("login"))
        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(Animal.objects.count(), 4)
        self.assertEqual(AnimalPhoto.objects.count(), 7)
        self.assertEqual(Submission.objects.count(), 1)
        self.assertEqual(VolunteerHour.objects.count(), 1)
        self.assertTrue(
            User.objects.get(email="admin@tailtrails.test").check_password("Trail123!")
        )
        self.assertEqual(Organization.current().name, "Second Chance Animal Center")
        self.assertEqual(Installation.current().mode, "demo")
        self.assertTrue(Installation.current().is_complete)
        self.assertContains(
            self.client.get(reverse("login")), "<code>Trail123!</code>", html=True
        )

    def test_demo_is_atomic_and_can_retry_after_failure(self):
        self.unlock()

        def fail_partway():
            User.objects.create(username="partial", email="partial@example.test")
            Organization.objects.create(name="Partial")
            raise ValidationError("Seed interrupted")

        with patch("shelter.demo.seed_demo_records", side_effect=fail_partway):
            response = self.client.post(reverse("setup"), {"mode": "demo"})
        self.assertContains(response, "Seed interrupted")
        self.assertFalse(User.objects.exists())
        self.assertFalse(Organization.objects.exists())
        self.assertFalse(Installation.current().is_complete)
        self.assertEqual(
            self.client.post(reverse("setup"), {"mode": "demo"}).status_code, 302
        )
        self.assertTrue(Installation.current().is_complete)

    def test_production_requires_admin_then_organization_and_stays_blank(self):
        admin = self.create_admin()
        self.assertEqual(admin.role, "Administrator")
        self.assertTrue(admin.check_password(self.admin_data()["password"]))
        self.assertEqual(admin.username, admin.email)
        self.assertNotIn(self.admin_data()["password"], str(dict(self.client.session)))
        self.assertFalse(Organization.objects.exists())
        self.assertFalse(Installation.current().is_complete)
        self.assertContains(self.client.get(reverse("setup")), "Name your organization")
        invalid = self.client.post(reverse("setup"), {"name": "   "})
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(Installation.current().is_complete)
        self.assertFalse(Organization.objects.exists())
        response = self.client.post(reverse("setup"), {"name": "  New Shelter  "})
        self.assertEqual(response.status_code, 302)
        org = Organization.objects.get()
        self.assertEqual(org.name, "New Shelter")
        self.assertFalse(org.logo)
        self.assertFalse(org.banner)
        self.assertFalse(org.favicon)
        self.assertEqual(User.objects.count(), 1)
        for model in (Animal, AnimalPhoto, Submission, VolunteerHour):
            self.assertFalse(model.objects.exists())
        self.assertTrue(Installation.current().is_complete)
        self.assertEqual(Installation.current().mode, "production")
        self.client.post(reverse("logout"))
        login_page = self.client.get(reverse("login"))
        self.assertNotContains(login_page, "Trail123!")
        self.assertNotContains(login_page, "admin@tailtrails.test")
        self.assertContains(login_page, "New Shelter")

    def test_admin_fields_validate_and_role_cannot_be_tampered(self):
        self.choose_production()
        too_long = "a" * 60 + "@" + "b" * 60 + "." + "c" * 40 + ".test"
        invalid_email = self.client.post(
            reverse("setup"), self.admin_data(email=too_long)
        )
        self.assertEqual(invalid_email.status_code, 200)
        self.assertIn("email", invalid_email.context["form"].errors)
        self.assertFalse(User.objects.exists())
        invalid = self.client.post(
            reverse("setup"), self.admin_data(phone="123", confirm_password="different")
        )
        self.assertContains(invalid, "Passwords do not match")
        self.assertFalse(User.objects.exists())
        weak = self.client.post(
            reverse("setup"),
            self.admin_data(
                password="onlyletterslong", confirm_password="onlyletterslong"
            ),
        )
        self.assertEqual(weak.status_code, 200)
        self.assertFalse(User.objects.exists())
        created = self.client.post(
            reverse("setup"),
            self.admin_data(
                role="Volunteer", is_active="", total_volunteer_hours="500"
            ),
        )
        self.assertEqual(created.status_code, 302)
        admin = User.objects.get()
        self.assertEqual(admin.role, "Administrator")
        self.assertTrue(admin.is_active)
        self.assertEqual(admin.total_hours, 0)

    def test_production_cannot_be_changed_to_demo_mid_setup(self):
        self.choose_production()
        with self.assertRaises(ValidationError):
            complete_demo_setup()
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())
        self.assertFalse(User.objects.exists())
        self.assertFalse(Animal.objects.exists())
        self.assertEqual(Installation.current().mode, "production")

    def test_second_session_cannot_create_a_second_admin(self):
        self.create_admin()
        outsider = Client()
        self.assertRedirects(
            outsider.get(reverse("setup")),
            reverse("login") + "?next=/setup",
            fetch_redirect_response=False,
        )
        response = outsider.post(
            reverse("setup"), self.admin_data(email="another@example.test")
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(User.objects.count(), 1)
        self.assertFalse(Installation.current().is_complete)

    def test_admin_can_resume_organization_step_after_logout(self):
        admin = self.create_admin()
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("setup")).status_code, 302)
        self.client.post(
            reverse("login"),
            {"email": admin.email, "password": self.admin_data()["password"]},
        )
        self.assertContains(self.client.get(reverse("setup")), "Name your organization")
        self.assertEqual(
            self.client.post(reverse("setup"), {"name": "Resumed Shelter"}).status_code,
            302,
        )
        self.assertTrue(Installation.current().is_complete)

    def test_access_code_resumes_selection_before_admin_creation(self):
        self.choose_production()
        self.client = Client()
        self.unlock()
        self.assertContains(
            self.client.get(reverse("setup")), "Create the first administrator"
        )
        self.assertEqual(Installation.current().mode, "production")

    def test_setup_and_demo_seed_cannot_reopen_completed_production(self):
        self.create_admin()
        self.client.post(reverse("setup"), {"name": "Permanent Shelter"})
        completed = Installation.current().completed_at
        self.client.logout()
        self.assertRedirects(
            self.client.post(reverse("setup"), {"mode": "demo"}), reverse("home")
        )
        call_command("initialize_instance", stdout=StringIO())
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Installation.current().completed_at, completed)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(Organization.current().name, "Permanent Shelter")
        self.assertFalse(Animal.objects.exists())

    def test_bootstrap_code_is_stable_until_setup_completes(self):
        output = StringIO()
        call_command("initialize_instance", stdout=output)
        installation = Installation.current()
        code = setup_code(installation)
        self.assertIn(code, output.getvalue())
        again = StringIO()
        call_command("initialize_instance", stdout=again)
        self.assertIn(code, again.getvalue())
        self.unlock()
        self.client.post(reverse("setup"), {"mode": "demo"})
        done = StringIO()
        call_command("initialize_instance", stdout=done)
        self.assertNotIn(code, done.getvalue())
        self.assertIn("complete", done.getvalue())

    def test_first_admin_password_is_preserved_exactly_for_login_and_changes(self):
        self.choose_production()
        password = "  River!482Green  "
        response = self.client.post(
            reverse("setup"),
            self.admin_data(password=password, confirm_password=password),
        )
        self.assertEqual(response.status_code, 302)
        admin = User.objects.get()
        self.assertTrue(admin.check_password(password))
        self.client.post(reverse("setup"), {"name": "Literal Password Shelter"})
        self.client.post(reverse("logout"))
        self.client.post(reverse("login"), {"email": admin.email, "password": password})
        self.assertEqual(int(self.client.session["_auth_user_id"]), admin.pk)
        other_session = Client()
        other_session.force_login(admin)
        session = self.client.session
        session["session_state"] = "keep"
        session.save()
        session_key = session.session_key
        new_password = "  Ocean!947Blue  "
        changed = self.client.post(
            reverse("account"),
            {
                "full_name": admin.full_name,
                "email": admin.email,
                "phone": admin.phone,
                "current_password": password,
                "new_password": new_password,
                "confirm_password": new_password,
            },
        )
        self.assertEqual(changed.status_code, 302)
        admin.refresh_from_db()
        self.assertTrue(admin.check_password(new_password))
        self.assertEqual(self.client.get(reverse("account")).status_code, 200)
        self.assertNotEqual(self.client.session.session_key, session_key)
        self.assertEqual(self.client.session["session_state"], "keep")
        self.assertEqual(other_session.get(reverse("account")).status_code, 302)
