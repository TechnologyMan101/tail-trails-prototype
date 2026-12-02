"""Animal empty states across roles, result layouts and branding samples."""


from .editor_client import EditorTestCase

from django.urls import reverse
from shelter.models import Animal
from . import test_django_app as fixtures



class AnimalEmptyStateTests(EditorTestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.TailTrailsTests.setUpTestData.__func__(cls)

    def use_role(self, user):
        if user:
            self.client.force_login(user)
        else:
            self.client.logout()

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

    def test_invalid_search_explains_how_to_recover(self):
        page = self.client.get(reverse("animals"), {"age_min": "-1"})
        self.assertContains(page, "Correct the highlighted filters and search again.")
        self.assertTrue(page.context["filter_form"].errors)

    def test_empty_branding_preview_has_no_fictional_animal_card(self):
        Animal.objects.all().delete()
        self.client.force_login(self.admin)
        page = self.client.get(reverse("organization"))
        self.assertContains(page, "No animals available", count=1)
        self.assertContains(
            page,
            "Animals available for adoption will appear here once they are listed.",
        )
        self.assertNotContains(page, "<strong>Sample animal</strong>")
        self.assertNotContains(page, 'class="branding-preview-animal"')
        self.assertContains(page, 'class="branding-preview-animals"', count=1)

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
