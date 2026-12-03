"""Confined setup and single-upload branding lifecycle regression tests."""

import io
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from .editor_client import EditorTestCase

from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from shelter.branding_uploads import cleanup_expired_branding_sessions
from shelter.forms import AccountForm, UserManageForm
from shelter.models import BrandingUploadSession, PendingBrandingUpload, Organization
from . import test_django_app as fixtures, test_setup as setup_fixtures



class SetupLayoutTests(EditorTestCase):
    unlock = setup_fixtures.SetupTests.unlock
    choose_production = setup_fixtures.SetupTests.choose_production
    admin_data = setup_fixtures.SetupTests.admin_data
    create_admin = setup_fixtures.SetupTests.create_admin

    def assert_confined(self, page):
        self.assertContains(page, '<div class="brand">')
        self.assertNotContains(page, '<a class="brand"')
        self.assertNotContains(page, 'class="sidebar"')
        self.assertNotContains(page, "Staff / volunteer login")
        self.assertNotContains(page, "Account settings")
        self.assertNotContains(page, "Return to public site")

    def test_each_setup_stage_has_no_navigation_except_authenticated_logout(self):
        self.assert_confined(self.client.get(reverse("setup")))
        self.assertRedirects(self.client.get(reverse("login")), reverse("setup"))
        self.unlock()
        self.assert_confined(self.client.get(reverse("setup")))
        self.client.post(reverse("setup"), {"mode": "production"})
        self.assert_confined(self.client.get(reverse("setup")))
        self.assertRedirects(self.client.get(reverse("login")), reverse("setup"))
        self.client.post(reverse("setup"), self.admin_data())
        page = self.client.get(reverse("setup"))
        self.assert_confined(page)
        self.assertContains(page, "Log out")
        for route in ("home", "animals", "account", "organization", "users", "login"):
            self.assertRedirects(self.client.get(reverse(route)), reverse("setup"))
        self.client.post(reverse("logout"))
        login = self.client.get(reverse("login"))
        self.assertEqual(login.status_code, 200)
        self.assert_confined(login)

    def test_weak_matching_setup_password_has_no_false_mismatch(self):
        self.choose_production()
        page = self.client.post(
            reverse("setup"),
            self.admin_data(
                password="onlyletterslong", confirm_password="onlyletterslong"
            ),
        )
        self.assertIn("password", page.context["form"].errors)
        self.assertNotIn("confirm_password", page.context["form"].errors)
        self.assertNotContains(page, "Passwords do not match")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class BrandingLifecycleTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    def setUp(self):
        self.client.force_login(self.admin)

    def stage(self, kind="logo"):
        response = self.client.post(
            reverse("branding_preview", args=[kind]),
            {
                "image": SimpleUploadedFile(
                    "original.png",
                    fixtures.make_png((320, 180), "red"),
                    content_type="image/png",
                )
            },
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def save_data(self, **updates):
        org = Organization.current()
        data = {
            "name": "Saved Shelter",
            "primary_color": org.primary_color,
            "secondary_color": org.secondary_color,
        }
        data.update(updates)
        return data

    def save(self, data):
        return self.client.post(
            reverse("organization"), data, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )

    def files(self, asset):
        return [Path(asset.original.path), Path(asset.preview.path)]

    def test_saved_branding_originals_download_by_kind_and_name(self):
        settings_url = reverse("organization")
        kinds = ("logo", "banner", "favicon")
        self.assertContains(self.client.get(settings_url), "Original unavailable", count=3)
        self.assertEqual(self.client.get(reverse("branding_original", args=["logo"])).status_code, 404)
        original_bytes = fixtures.make_png((320, 180), "red")
        tokens = {f"{kind}_pending_token": self.stage(kind)["pending_token"] for kind in kinds}
        self.assertEqual(self.save(self.save_data(**tokens)).status_code, 200)
        page = self.client.get(settings_url)
        self.assertNotContains(page, "Original unavailable")
        for kind in kinds:
            url = reverse("branding_original", args=[kind])
            self.assertContains(page, url)
            response = self.client.get(url)
            self.assertEqual(response["Content-Disposition"], 'attachment; filename="original.png"')
            self.assertEqual(b"".join(response.streaming_content), original_bytes)
        org = Organization.current()
        org.banner_original.storage.delete(org.banner_original.name)
        self.assertContains(self.client.get(settings_url), "Original unavailable", count=1)
        self.assertEqual(self.client.get(reverse("branding_original", args=["banner"])).status_code, 404)
        for non_admin in (self.employee, self.volunteer):
            self.client.force_login(non_admin)
            self.assertEqual(self.client.get(reverse("branding_original", args=["logo"])).status_code, 403)

    def test_logo_alpha_survives_preview_save_and_reload(self):
        image = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        image.paste((240, 100, 50, 255), (35, 35, 65, 65))
        content = io.BytesIO()
        image.save(content, "PNG")
        url = reverse("branding_preview", args=["logo"])
        preview = self.client.post(
            url, {"image": SimpleUploadedFile("transparent.png", content.getvalue(), content_type="image/png")}
        ).json()
        response = self.client.get(preview["preview_url"])
        self.assertEqual(response["Content-Type"], "image/png")
        with Image.open(io.BytesIO(b"".join(response.streaming_content))) as decoded:
            self.assertEqual(decoded.getpixel((0, 0))[3], 0)
        self.assertEqual(
            self.save(self.save_data(logo_pending_token=preview["pending_token"])).status_code,
            200,
        )
        with Organization.current().logo.open("rb") as saved, Image.open(saved) as decoded:
            self.assertEqual(decoded.getpixel((0, 0))[3], 0)
        response = self.client.get(url)
        self.assertEqual(response["Content-Type"], "image/png")
        with Image.open(io.BytesIO(response.content)) as decoded:
            self.assertEqual(decoded.getpixel((0, 0))[3], 0)

    def test_all_assets_save_by_reference_without_reupload_and_preserve_aspect(self):
        tokens = {}
        temporary = []
        for kind in ("logo", "banner", "favicon"):
            result = self.stage(kind)
            response = self.client.get(result["preview_url"])
            with Image.open(
                io.BytesIO(b"".join(response.streaming_content))
            ) as preview:
                self.assertAlmostEqual(
                    preview.width / preview.height, 320 / 180, places=2
                )
            tokens[kind + "_pending_token"] = result["pending_token"]
            tokens[kind + "_crop"] = '{"x":0.25,"y":0,"width":0.5,"height":1}'
            temporary += self.files(
                PendingBrandingUpload.objects.get(pk=result["pending_token"])
            )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.save(self.save_data(**tokens))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PendingBrandingUpload.objects.exists())
        self.assertFalse(BrandingUploadSession.objects.exists())
        self.assertNotIn("branding_upload_session", self.client.session)
        self.assertTrue(all(not file.exists() for file in temporary))
        org = Organization.current()
        for kind in ("logo", "banner", "favicon"):
            self.assertTrue(Path(getattr(org, kind).path).exists())
            self.assertEqual(getattr(org, kind + "_original_filename"), "original.png")
        self.assertEqual(org.name, "Saved Shelter")

    def test_invalid_form_keeps_draft_and_crop_for_metadata_only_retry(self):
        token = self.stage()["pending_token"]
        asset = PendingBrandingUpload.objects.get(pk=token)
        response = self.save(self.save_data(name="", logo_pending_token=token))
        self.assertEqual(response.status_code, 400)
        self.assertTrue(all(file.exists() for file in self.files(asset)))
        with self.captureOnCommitCallbacks(execute=True):
            response = self.save(self.save_data(logo_pending_token=token))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PendingBrandingUpload.objects.exists())

    def test_preview_and_tokens_are_private_owned_typed_and_expiring(self):
        result = self.stage()
        asset = PendingBrandingUpload.objects.get(pk=result["pending_token"])
        private_url = "/media/" + asset.original.name
        self.assertNotEqual(self.client.get(private_url).status_code, 200)
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(result["preview_url"]).status_code, 403)
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(result["preview_url"]).status_code, 403)
        self.client.force_login(self.admin)
        response = self.save(
            self.save_data(banner_pending_token=result["pending_token"])
        )
        self.assertEqual(response.status_code, 400)
        original_name = Organization.current().name
        BrandingUploadSession.objects.filter(pk=asset.session_id).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(self.client.get(result["preview_url"]).status_code, 404)
        self.assertEqual(
            self.save(
                self.save_data(logo_pending_token=result["pending_token"])
            ).status_code,
            400,
        )
        self.assertEqual(Organization.current().name, original_name)

    def test_other_admin_cannot_read_or_commit_reference(self):
        result = self.stage()
        self.employee.role = "Administrator"
        self.employee.save(update_fields=["role"])
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(result["preview_url"]).status_code, 404)
        self.assertEqual(
            self.save(
                self.save_data(logo_pending_token=result["pending_token"])
            ).status_code,
            400,
        )

    def test_discard_removes_only_pending_files_and_expiry_cleanup_does_same(self):
        result = self.stage()
        temporary = self.files(
            PendingBrandingUpload.objects.get(pk=result["pending_token"])
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("branding_preview", args=["logo"]), {"action": "discard"}
            )
        self.assertTrue(all(not file.exists() for file in temporary))
        self.assertFalse(PendingBrandingUpload.objects.exists())
        result = self.stage("banner")
        asset = PendingBrandingUpload.objects.get(pk=result["pending_token"])
        temporary = self.files(asset)
        BrandingUploadSession.objects.filter(pk=asset.session_id).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(cleanup_expired_branding_sessions(), 1)
        self.assertTrue(all(not file.exists() for file in temporary))
        self.assertFalse(BrandingUploadSession.objects.exists())

    def test_cleanup_command_includes_branding_sessions(self):
        result = self.stage()
        asset = PendingBrandingUpload.objects.get(pk=result["pending_token"])
        BrandingUploadSession.objects.filter(pk=asset.session_id).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.captureOnCommitCallbacks(execute=True):
            call_command("cleanup_photo_batches", stdout=io.StringIO())
        self.assertFalse(PendingBrandingUpload.objects.exists())

    def test_later_asset_failure_preserves_saved_assets_and_draft_for_retry(self):
        from shelter.branding_images import process_branding_asset

        org = Organization.current()
        process_branding_asset(
            org,
            "logo",
            upload=SimpleUploadedFile("old.png", fixtures.make_png((20, 20), "blue")),
        )
        saved = (org.logo.name, org.logo_original.name)
        token1, token2 = (
            self.stage()["pending_token"],
            self.stage("banner")["pending_token"],
        )

        def fail_banner(instance, kind, **kwargs):
            if kind == "banner":
                from django.core.exceptions import ValidationError

                raise ValidationError("Image processing failed.")
            return process_branding_asset(instance, kind, **kwargs)

        before = set(Path(org.logo.storage.location).rglob("*"))
        with patch(
            "shelter.branding_uploads.process_branding_asset", side_effect=fail_banner
        ):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.save(
                    self.save_data(
                        logo_pending_token=token1, banner_pending_token=token2
                    )
                )
        self.assertEqual(response.status_code, 400)
        org.refresh_from_db()
        self.assertEqual((org.logo.name, org.logo_original.name), saved)
        self.assertTrue(Path(org.logo.path).exists())
        self.assertEqual(PendingBrandingUpload.objects.count(), 2)
        after_files = {
            p for p in Path(org.logo.storage.location).rglob("*") if p.is_file()
        }
        self.assertTrue(after_files.issubset(before))

    def test_organization_preview_uses_homepage_featured_animals(self):
        preview = self.client.get(reverse("organization"))
        home = self.client.get(reverse("home"))
        self.assertEqual(
            list(preview.context["preview_animals"]), list(home.context["animals"])
        )
        self.assertContains(preview, 'id="homepage-preview"', count=1)

    def test_weak_matching_user_and_account_passwords_do_not_claim_mismatch(self):
        form = UserManageForm(
            data={
                "full_name": "Example",
                "email": "new@example.test",
                "phone": "6195550100",
                "role": "Volunteer",
                "is_active": "on",
                "password": "onlyletterslong",
                "confirm_password": "onlyletterslong",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("password", form.errors)
        self.assertNotIn("confirm_password", form.errors)
        form = AccountForm(
            data={
                "full_name": self.admin.full_name,
                "email": self.admin.email,
                "phone": self.admin.phone,
                "new_password": "onlyletterslong",
                "confirm_password": "onlyletterslong",
            },
            instance=self.admin,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("at least one", str(form.errors))
        self.assertNotIn("confirm_password", form.errors)

    def test_missing_pending_file_returns_styled_form_error_and_keeps_settings(self):
        result = self.stage()
        asset = PendingBrandingUpload.objects.get(pk=result["pending_token"])
        Path(asset.original.path).unlink()
        name = Organization.current().name
        response = self.save(self.save_data(logo_pending_token=result["pending_token"]))
        self.assertEqual(response.status_code, 400)
        self.assertIn("unavailable", response.json()["errors"]["__all__"][0]["message"])
        self.assertEqual(Organization.current().name, name)

    def test_invalid_crop_cannot_commit_and_sex_icons_have_accessible_svg(self):
        result = self.stage()
        response = self.save(
            self.save_data(
                logo_pending_token=result["pending_token"],
                logo_crop='{"x":0.8,"y":0,"width":0.5,"height":1}',
            )
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("logo_crop", response.json()["errors"])
        page = self.client.get(reverse("animals"))
        self.assertContains(page, 'class="sex-symbol" role="img" aria-label="Male"')
        self.assertContains(page, '<svg viewBox="0 0 24 24" aria-hidden="true"')
