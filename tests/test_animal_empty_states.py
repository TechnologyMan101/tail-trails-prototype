"""Animal empty states and card rendering across home, search and branding."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from shelter.models import Animal, AnimalPhoto

from . import test_django_app as fixtures
from .editor_client import EditorTestCase

class AnimalEmptyStateTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    def use_role(self, user):
        if user:
            self.client.force_login(user)
        else:
            self.client.logout()

    def add_featured_test_animals(self):
        Animal.objects.bulk_create(
            Animal(
                animal_id=f"TT-ROTATE-{i}",
                name=name,
                status="Available",
                is_archived=name == "Archived test",
                age=2,
                intake_date=date(2026, 1, 1),
                placed_date=date(2026, 1, 1),
            )
            for i, name in enumerate(("aster", "Basil", "Daisy", "Zinnia", "Archived test"))
        )

    def test_featured_animals_wrap_in_name_order_from_the_epoch(self):
        self.add_featured_test_animals()
        roster = ["aster", "Basil", "Daisy", "Milo", "Zinnia"]
        for day, start in enumerate((0, 3, 1, 4, 2, 0)):
            with self.subTest(day=day), patch(
                "shelter.views.timezone.localdate", return_value=date(1970, 1, 1) + timedelta(days=day)
            ):
                page = self.client.get(reverse("home"))
                expected = [roster[(start + offset) % len(roster)] for offset in range(3)]
                self.assertEqual([animal.name for animal in page.context["animals"]], expected)

        Animal.objects.filter(name__in=("Basil", "Zinnia")).delete()
        for day in (0, 1):
            with self.subTest(small_roster_day=day), patch(
                "shelter.views.timezone.localdate", return_value=date(1970, 1, 1) + timedelta(days=day)
            ):
                page = self.client.get(reverse("home"))
                self.assertEqual([animal.name for animal in page.context["animals"]], ["aster", "Daisy", "Milo"])

    @override_settings(TIME_ZONE="America/Los_Angeles")
    def test_featured_rotation_uses_local_midnight_and_matches_branding_preview(self):
        self.add_featured_test_animals()
        self.client.force_login(self.admin)
        roster = ["aster", "Basil", "Daisy", "Milo", "Zinnia"]
        for instant, local_day in (
            (datetime(2026, 3, 9, 6, 59, tzinfo=UTC), date(2026, 3, 8)),
            (datetime(2026, 3, 9, 7, 0, tzinfo=UTC), date(2026, 3, 9)),
        ):
            with self.subTest(instant=instant), patch("django.utils.timezone.now", return_value=instant):
                start = ((local_day - date(1970, 1, 1)).days * 3) % len(roster)
                expected = [roster[(start + offset) % len(roster)] for offset in range(3)]
                for route, context_key in (("home", "animals"), ("organization", "preview_animals")):
                    page = self.client.get(reverse(route))
                    self.assertEqual([animal.name for animal in page.context[context_key]], expected)

    def test_home_search_and_branding_use_one_query_for_published_covers(self):
        self.add_featured_test_animals()
        first = Animal.objects.get(name="aster")
        AnimalPhoto.objects.bulk_create(
            [
                AnimalPhoto(animal=first, external_url="/private.jpg", position=0),
                AnimalPhoto(animal=first, external_url="/shown.jpg", position=1, is_published=True),
                AnimalPhoto(animal=first, external_url="/second.jpg", position=2, is_published=True),
            ]
        )
        with patch("shelter.views.timezone.localdate", return_value=date(1970, 1, 1)):
            for route, query in (("home", {}), ("animals", {"view": "rows"}), ("organization", {})):
                with self.subTest(route=route):
                    self.use_role(self.admin if route == "organization" else None)
                    with CaptureQueriesContext(connection) as queries:
                        page = self.client.get(reverse(route), query)
                    photo_queries = [q for q in queries if '"shelter_animalphoto"' in q["sql"]]
                    self.assertEqual(len(photo_queries), 1)
                    self.assertContains(page, 'src="/shown.jpg"')
                    self.assertNotContains(page, 'src="/private.jpg"')
                    self.assertNotContains(page, 'src="/second.jpg"')

    def test_only_public_search_shows_back_to_home(self):
        url = reverse("animals")
        self.assertContains(self.client.get(url), "Back to home")
        self.client.force_login(self.volunteer)
        self.assertNotContains(self.client.get(url), "Back to home")

    def test_animal_search_subtitle_matches_for_every_role(self):
        for user in (None, self.volunteer, self.employee, self.admin):
            with self.subTest(user=user):
                self.use_role(user)
                page = self.client.get(reverse("animals"))
                self.assertContains(
                    page, "<p>Search, filter, and review animal profiles.</p>", html=True
                )
                self.assertNotContains(page, "Only available, non-archived animals are shown")

    def test_empty_home_for_every_role(self):
        Animal.objects.all().delete()
        for user in (None, self.volunteer, self.employee, self.admin):
            with self.subTest(user=user):
                self.use_role(user)
                page = self.client.get(reverse("home"))
                self.assertContains(page, "No animals available", count=1)
                self.assertContains(page, "Please check back soon.")
                self.assertContains(
                    page, 'class="animal-empty-state" role="status"', count=1
                )

    def test_empty_cards_and_rows_for_every_role(self):
        Animal.objects.all().delete()
        for user in (None, self.volunteer, self.employee, self.admin):
            self.use_role(user)
            for layout in ("cards", "rows"):
                with self.subTest(user=user, layout=layout):
                    page = self.client.get(reverse("animals"), {"view": layout})
                    self.assertContains(page, "0 animals")
                    self.assertContains(
                        page, "No animals listed" if user else "No animals available"
                    )
                    self.assertContains(
                        page, 'class="animal-empty-state" role="status"', count=1
                    )
                    self.assertNotContains(page, 'class="animal-results-table"')
                    self.assertNotContains(page, ">Clear filters</a>")
                    if user in (self.employee, self.admin):
                        self.assertContains(page, "Add animal")

    def test_unmatched_search_provides_clear_filters_in_both_layouts_for_all_roles(
        self,
    ):
        for user in (None, self.volunteer, self.employee, self.admin):
            self.use_role(user)
            for layout in ("cards", "rows"):
                with self.subTest(user=user, layout=layout):
                    page = self.client.get(
                        reverse("animals"), {"q": "NoSuchAnimalXYZ", "view": layout}
                    )
                    self.assertContains(page, "No animals found", count=1)
                    self.assertContains(page, "No animals match these filters.")
                    self.assertContains(
                        page,
                        f'href="{reverse("animals")}?view={layout}">Clear filters</a>',
                    )
                    self.assertNotContains(page, "Please check back soon.")

    def test_card_tags_omit_whitespace_on_home_search_and_branding(self):
        Animal.objects.filter(pk=self.available.pk).update(color=" \t ")
        chips = '<div class="chips"><span>Dog</span><span>Kennel</span></div>'
        self.assertContains(self.client.get(reverse("home")), chips, html=True)
        self.client.force_login(self.admin)
        for view in ("animals", "organization"):
            with self.subTest(view=view):
                self.assertContains(self.client.get(reverse(view)), chips, html=True)

    def test_invalid_search_explains_how_to_recover(self):
        page = self.client.get(reverse("animals"), {"age_min": "-1"})
        self.assertContains(page, "Correct the highlighted filters and search again.")
        self.assertTrue(page.context["filter_form"].errors)

    def test_only_signed_in_users_can_filter_animal_search_by_status(self):
        for user in (None, self.volunteer, self.employee, self.admin):
            self.use_role(user)
            signed_in = user is not None
            params = {"status": "Not Available"}
            with self.subTest(user=user):
                page = self.client.get(reverse("animals"), params)
                self.assertEqual("status" in page.context["filter_form"].fields, signed_in)
                appeared = list(page.context["animals"])
                self.assertEqual(self.available in appeared, not signed_in)
                self.assertEqual(self.hidden in appeared, user is not None)
                suggestions = self.client.get(
                    reverse("animal_search_options"), {**params, "field": "q"}
                ).json()["results"]
                self.assertEqual(
                    self.available.name in [item["name"] for item in suggestions],
                    not signed_in,
                )

    def test_empty_branding_preview_has_no_fictional_animal_card(self):
        Animal.objects.all().delete()
        self.client.force_login(self.admin)
        page = self.client.get(reverse("organization"))
        self.assertContains(page, "No animals available", count=1)
        self.assertContains(
            page,
            "Animals available for adoption will appear here once they are listed.",
        )
        self.assertTemplateNotUsed(page, "_animal_card.html")
        self.assertContains(page, 'class="animal-grid"', count=1)

    def test_hidden_animals_do_not_fill_public_or_branding_empty_states(self):
        Animal.objects.all().update(is_archived=True)
        for route in ("home", "animals"):
            page = self.client.get(reverse(route))
            self.assertContains(page, "No animals available")
            self.assertNotContains(page, self.available.name)
        self.client.force_login(self.admin)
        self.assertContains(
            self.client.get(reverse("organization")), "No animals available"
        )
        Animal.objects.all().update(is_archived=False, status="Adopted")
        self.client.logout()
        for route in ("home", "animals"):
            self.assertContains(self.client.get(reverse(route)), "No animals available")
        self.client.force_login(self.admin)
        self.assertContains(
            self.client.get(reverse("organization")), "No animals available"
        )

    def test_populated_views_show_real_animals_without_empty_messages(self):
        for user in (None, self.volunteer, self.employee, self.admin):
            self.use_role(user)
            for route, params in (
                ("home", {}),
                ("animals", {"view": "cards"}),
                ("animals", {"view": "rows"}),
            ):
                page = self.client.get(reverse(route), params)
                self.assertContains(page, self.available.name)
                self.assertNotContains(page, 'class="animal-empty-state"')
        self.assertNotContains(
            self.client.get(reverse("organization")), 'class="animal-empty-state"'
        )

    def test_search_layouts_show_paw_placeholder_when_animal_has_no_photo(self):
        for user in (None, self.employee):
            self.use_role(user)
            for layout in ("cards", "rows"):
                with self.subTest(user=user, layout=layout):
                    params = {"q": self.available.name, "view": layout}
                    page = self.client.get(reverse("animals"), params)
                    self.assertNotContains(page, 'class="animal-photo-placeholder"')
                    self.available.photos.all().update(is_published=False)
                    page = self.client.get(reverse("animals"), params)
                    self.assertTemplateUsed(page, "_animal_photo_placeholder.html")
                    self.assertContains(page, 'aria-label="No photo available"', count=1)
                    self.available.photos.all().update(is_published=True)

    def test_status_badges_appear_only_on_signed_in_search_cards(self):
        for user in (None, self.volunteer, self.employee, self.admin):
            with self.subTest(user=user):
                self.use_role(user)
                home = self.client.get(reverse("home"))
                self.assertNotContains(home, 'class="status-badge"')
                destination = reverse("animals") + ("?status=Available" if user else "")
                self.assertContains(home, f'href="{destination}">Browse available animals')
                self.assertNotContains(self.client.get(destination), self.hidden.name)
                cards = self.client.get(reverse("animals"), {"view": "cards"})
                if user:
                    self.assertContains(cards, '<b class="status-badge">Not Available</b>', html=True)
                else:
                    self.assertNotContains(cards, 'class="status-badge"')
                    rows = self.client.get(reverse("animals"), {"view": "rows"})
                    self.assertNotContains(rows, "Status / location")
        self.assertNotContains(self.client.get(reverse("organization")), 'class="status-badge"')

    def test_animal_profile_status_is_only_shown_to_signed_in_users(self):
        url = reverse("animal_profile", args=[self.available.pk])
        self.assertNotContains(self.client.get(url), 'class="status-badge static"')
        for user in (self.volunteer, self.employee, self.admin):
            with self.subTest(user=user):
                self.use_role(user)
                self.assertContains(
                    self.client.get(url), '<span class="status-badge static">Available</span>', html=True
                )

    def test_login_subtitle_and_missing_display_name(self):
        login = reverse("login")
        page = self.client.get(login)
        self.assertRegex(
            page.content.decode(),
            r'Care starts with<br> good information\.</h1>\s*'
            r'<p>Sign into your staff or volunteer account\.</p>',
        )
        type(self.volunteer).objects.filter(pk=self.volunteer.pk).update(full_name="")
        page = self.client.post(
            login, {"email": self.volunteer.email, "password": "Trail123!"}, follow=True
        )
        self.assertRedirects(page, reverse("animals"))
        self.assertContains(page, "Welcome back!")

    def test_clear_search_keeps_layout_and_profile_reuses_paw_placeholder(self):
        search = reverse("animals")
        for view in ("cards", "rows"):
            page = self.client.get(search, {"q": self.available.name, "view": view})
            self.assertContains(
                page, f'href="{search}?view={view}" data-search-clear'
            )
        self.available.photos.update(is_published=False)
        profile = self.client.get(reverse("animal_profile", args=[self.available.pk]))
        self.assertTemplateUsed(profile, "_animal_photo_placeholder.html")
        self.assertContains(profile, 'aria-label="No photo available"', count=1)

    def test_cards_omit_blank_color_and_keep_populated_tags(self):
        self.client.force_login(self.admin)
        for color in ("", "Tan"):
            Animal.objects.filter(pk=self.available.pk).update(color=color)
            color_tag = f"<span>{color}</span>" if color else ""
            for route, params in (
                ("home", {}),
                ("animals", {"view": "cards", "q": self.available.name}),
                ("organization", {}),
            ):
                with self.subTest(route=route, color=color):
                    page = self.client.get(reverse(route), params)
                    self.assertContains(page, self.available.name)
                    self.assertContains(
                        page,
                        '<div class="chips"><span>Dog</span>'
                        f"{color_tag}<span>Kennel</span></div>",
                        count=1,
                        html=True,
                    )
