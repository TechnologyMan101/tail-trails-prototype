from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from shelter.models import Installation, Organization


class PwaTests(TestCase):
    def test_setup_pages_do_not_offer_installation(self):
        page = self.client.get(reverse("setup"))
        self.assertNotContains(page, 'rel="manifest"')
        self.assertNotContains(page, "data-worker-url")

    def test_finished_installation_advertises_manifest_and_worker(self):
        Installation.objects.create(completed_at=timezone.now())
        Organization.objects.create(name="Harbor Shelter", primary_color="#234567")
        page = self.client.get(reverse("home"))
        self.assertContains(page, f'rel="manifest" href="{reverse("pwa_manifest")}"')
        self.assertContains(page, f'data-worker-url="{reverse("pwa_worker")}"')

        manifest = self.client.get(reverse("pwa_manifest"))
        self.assertEqual(manifest["Content-Type"], "application/manifest+json")
        data = manifest.json()
        self.assertEqual(data["name"], "Harbor Shelter")
        self.assertEqual(data["theme_color"], "#234567")
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["scope"], reverse("home"))
        self.assertEqual(data["id"], data["start_url"])
        self.assertEqual({icon["sizes"] for icon in data["icons"]}, {"192x192", "512x512"})

        worker = self.client.get(reverse("pwa_worker"))
        self.assertEqual(worker["Content-Type"], "text/javascript")
        self.assertIn("no-store", worker["Cache-Control"])
        fallback = self.client.get(reverse("pwa_offline"))
        self.assertContains(fallback, "Connection unavailable")
        self.assertNotContains(fallback, "Harbor Shelter")
