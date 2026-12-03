from datetime import timedelta
from uuid import uuid4

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from shelter.edit_leases import revision, resource_key
from shelter.models import EditLease, Organization
from . import test_django_app as fixtures


class EditLeaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    animal_form_data = fixtures.TailTrailsTests.animal_form_data

    def claim(self, client, target, token, action="acquire", saved_revision=None):
        if saved_revision is None:
            target.refresh_from_db()
            saved_revision = revision(target)
        return client.post(
            reverse("edit_lease", args=[target._meta.model_name, target.pk]),
            {
                "action": action,
                "token": str(token),
                "revision": saved_revision,
            },
        )

    def test_same_user_second_tab_and_other_staff_cannot_take_over(self):
        self.client.force_login(self.admin)
        other_staff = Client()
        other_staff.force_login(self.employee)
        first, second = uuid4(), uuid4()
        self.assertEqual(self.claim(self.client, self.available, first).status_code, 200)
        response = self.claim(self.client, self.available, second)
        self.assertEqual(response.status_code, 409)
        self.assertIn("another tab", response.json()["error"])
        response = self.claim(other_staff, self.available, first)
        self.assertEqual(response.status_code, 409)
        self.assertIn(self.admin.full_name, response.json()["error"])
        self.assertEqual(self.claim(self.client, self.available, second, "renew").status_code, 409)
        self.assertFalse(self.claim(other_staff, self.available, first, "release").json()["released"])
        self.assertEqual(self.claim(self.client, self.available, first, "renew").status_code, 200)
        self.assertTrue(self.claim(self.client, self.available, first, "release").json()["released"])
        self.assertEqual(self.claim(other_staff, self.available, second).status_code, 200)

    def test_expired_tab_cannot_save_and_waiting_tab_must_load_latest(self):
        self.client.force_login(self.admin)
        old, replacement, waiting = uuid4(), uuid4(), uuid4()
        self.available.refresh_from_db()
        old_revision = revision(self.available)
        self.claim(self.client, self.available, old)
        EditLease.objects.filter(resource=resource_key(self.available)).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(self.claim(self.client, self.available, old, "renew").status_code, 409)
        self.assertEqual(self.claim(self.client, self.available, replacement).status_code, 200)
        url = reverse("animal_edit", args=[self.available.pk])
        stale = self.client.post(url, self.animal_form_data(name="Stale edit", edit_lease_token=old))
        self.assertContains(stale, "Stale edit", status_code=409)
        self.assertContains(stale, "data-edit-lease-lost", status_code=409)
        self.assertEqual(
            self.client.post(url, self.animal_form_data(name="Saved edit", edit_lease_token=replacement)).status_code,
            302,
        )
        self.available.refresh_from_db()
        self.assertEqual(self.available.name, "Saved edit")
        self.assertFalse(EditLease.objects.filter(resource=resource_key(self.available)).exists())
        self.assertTrue(
            self.claim(self.client, self.available, waiting, saved_revision=old_revision).json()["stale"]
        )

    def test_validation_keeps_lock_and_delete_requires_ownership(self):
        self.client.force_login(self.admin)
        token = uuid4()
        self.claim(self.client, self.available, token)
        edit = reverse("animal_edit", args=[self.available.pk])
        response = self.client.post(edit, self.animal_form_data(name="", edit_lease_token=token))
        self.assertContains(response, f'value="{token}"')
        self.assertEqual(self.claim(self.client, self.available, uuid4()).status_code, 409)
        path = reverse("animal_delete", args=[self.available.pk])
        self.assertEqual(self.client.post(path, {"confirm": "on", "password": "Trail123!"}).status_code, 409)
        self.assertTrue(type(self.available).objects.filter(pk=self.available.pk).exists())

    def test_branding_lease_is_independent_and_save_releases_it(self):
        self.client.force_login(self.admin)
        org = Organization.current()
        first, second = uuid4(), uuid4()
        self.assertEqual(self.claim(self.client, self.available, first).status_code, 200)
        self.assertEqual(self.claim(self.client, org, first).status_code, 200)
        self.assertEqual(self.claim(self.client, org, second).status_code, 409)
        old_revision = revision(org)
        settings_url = reverse("organization")
        data = {"name": "Updated shelter", "primary_color": "#245C4A", "secondary_color": "#D47A45"}
        self.assertEqual(self.client.post(settings_url, data).status_code, 409)
        preview_url = reverse("branding_preview", args=["logo"])
        self.assertEqual(self.client.post(preview_url, {"action": "start", "edit_lease_token": second}).status_code, 409)
        response = self.client.post(settings_url, {**data, "edit_lease_token": first})
        self.assertRedirects(response, settings_url)
        bookmarked = self.client.get(settings_url + "?saved=1")
        self.assertContains(bookmarked, "Checking whether this editor is available")
        self.assertContains(bookmarked, "data-edit-lease-retry")
        self.assertEqual(self.claim(self.client, org, second, saved_revision=old_revision).status_code, 409)
        org.refresh_from_db()
        self.assertEqual(org.name, "Updated shelter")
        self.assertEqual(self.claim(self.client, org, second).status_code, 200)
        self.assertEqual(self.claim(self.client, self.available, first, "renew").status_code, 200)

    def test_volunteers_can_view_and_suggest_but_cannot_acquire(self):
        self.client.force_login(self.admin)
        self.claim(self.client, self.available, uuid4())
        volunteer = Client()
        volunteer.force_login(self.volunteer)
        self.assertEqual(self.claim(volunteer, self.available, uuid4()).status_code, 403)
        self.assertEqual(volunteer.get(reverse("animal_profile", args=[self.available.pk])).status_code, 200)
        self.assertEqual(volunteer.post(
            reverse("submit_update", args=[self.available.pk]), {"notes": "Observation"}
        ).status_code, 302)
