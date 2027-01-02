"""Subcategories and the Categories menu."""

import importlib
import re

from django.apps import apps as live_apps
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from store.models import Category, Product

from .factories import image_file, make_admin, make_listing, make_product, make_user
from .test_seller import listing_data

starters = importlib.import_module("store.migrations.0013_starter_subcategories")


def child(name, parent, **extra):
    return Category.objects.create(name=name, parent=parent, **extra)


class SubcategoryTestCase(TestCase):
    def setUp(self):
        self.electronics = Category.objects.create(name="Electronics")
        self.laptops = child("Laptops", self.electronics)
        self.audio = child("Audio", self.electronics)


class RuleTests(SubcategoryTestCase):
    def refuse(self, category, parent):
        category.parent = parent
        with self.assertRaises(ValidationError) as caught:
            category.full_clean()
        self.assertIn("parent", caught.exception.message_dict)

    def test_one_level_only(self):
        self.refuse(Category(name="Gaming"), self.laptops)  # child of a child
        self.refuse(self.electronics, self.electronics)  # its own parent
        self.refuse(self.electronics, Category.objects.create(name="Gadgets"))
        self.laptops.refresh_from_db()
        self.laptops.full_clean()

    def test_admin_applies_the_rules(self):
        self.client.force_login(make_admin())
        r = self.client.post(reverse("admin:store_category_add"), {
            "name": "Gaming", "slug": "gaming", "is_active": "on",
            "parent": self.laptops.pk})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Category.objects.filter(name="Gaming").exists())

    def test_icon_and_rule_come_from_the_parent(self):
        Category.objects.filter(pk=self.electronics.pk).update(selling_rule="Be careful")
        self.laptops.refresh_from_db()
        self.assertEqual((self.laptops.shown_icon, self.laptops.rule),
                         ("electronics", "Be careful"))
        self.laptops.selling_rule = "My own"
        self.assertEqual(self.laptops.rule, "My own")


class StarterTests(TestCase):
    def test_created_once_and_only_under_existing_parents(self):
        names = {"Tables", "Chairs", "Storage"}  # Furniture comes from a migration
        furniture = Category.objects.get(slug="furniture")
        self.assertEqual(set(furniture.children.values_list("name", flat=True)), names)
        self.assertFalse(Category.objects.filter(name="Cricket").exists())
        sports = Category.objects.create(name="Sports")
        taken = Category.objects.create(name="Gym")
        for _ in range(2):
            starters.forwards(live_apps, None)
            self.assertEqual(
                set(sports.children.values_list("name", "slug")),
                {("Cricket", "cricket"), ("Football", "football"),
                 ("Badminton", "badminton")})
        taken.refresh_from_db()
        self.assertIsNone(taken.parent)


class CategoryPageTests(SubcategoryTestCase):
    def setUp(self):
        super().setUp()
        self.products = {
            name: make_product(name, category=category) for name, category in [
                ("Kettle", self.electronics), ("ThinkPad", self.laptops),
                ("MacBook", self.laptops), ("Speaker", self.audio)]}
        make_listing(make_user(), name="Waiting", category=self.laptops, status="pending")

    def names(self, url, **params):
        r = self.client.get(url, params)
        return {p.name for p in r.context["page"]}, r

    def test_parent_page_includes_subcategories_with_chips(self):
        names, r = self.names(self.electronics.get_absolute_url())
        self.assertEqual(names, set(self.products))
        self.assertContains(r, "4 items found")
        self.assertContains(r, 'aria-current="page" href="/category/electronics/">All')
        self.assertContains(r, 'href="/category/laptops/">Laptops (2)</a>')
        self.assertContains(r, 'href="/category/audio/">Audio (1)</a>')

    def test_subcategory_page(self):
        names, r = self.names(self.laptops.get_absolute_url())
        self.assertEqual(names, {"ThinkPad", "MacBook"})
        self.assertContains(
            r, '<li class="breadcrumb-item"><a href="/category/electronics/">')
        self.assertContains(r, 'aria-current="page" href="/category/laptops/">')

    def test_category_filter_includes_subcategories(self):
        names, r = self.names(reverse("store:shop"), category="electronics")
        self.assertEqual(names, set(self.products))
        self.assertContains(r, "Electronics › Laptops")

    def test_admin_count_includes_subcategories(self):
        self.client.force_login(make_admin())
        r = self.client.get(reverse("admin:store_category_changelist"))
        counts = {c.name: c._product_count for c in r.context["cl"].result_list}
        self.assertEqual((counts["Electronics"], counts["Laptops"], counts["Audio"]),
                         (5, 3, 1))


class SellFormTests(SubcategoryTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(make_user())
        self.url = reverse("seller:product_create")

    def test_subcategory_can_be_chosen(self):
        self.assertContains(
            self.client.get(self.url),
            f'<option value="{self.laptops.pk}">Electronics › Laptops</option>')
        self.client.post(self.url, listing_data(self.laptops, photos=image_file()))
        self.assertEqual(Product.objects.get().category, self.laptops)

    def test_hidden_parent_hides_its_subcategories(self):
        Category.objects.filter(pk=self.electronics.pk).update(is_active=False)
        r = self.client.post(self.url, listing_data(self.laptops))
        self.assertIn("category", r.context["form"].errors)

    def test_subcategory_shows_the_rule_of_its_parent(self):
        thermometers = child("Thermometers", Category.objects.get(slug="health-wellness"))
        self.assertContains(
            self.client.get(self.url),
            f'data-rule-for="{thermometers.pk}"><strong>Health &amp; Wellness › '
            "Thermometers:</strong> Medicines are not allowed")


class MenuTests(SubcategoryTestCase):
    def menu(self):
        html = self.client.get("/terms/").content.decode()
        return html[html.index("data-category-menu"):html.index('href="/seller/products/new/"')]

    def test_only_categories_with_live_products(self):
        make_listing(make_user(), category=self.audio, status="pending")
        self.assertIn("Nothing for sale yet", self.menu())
        make_product(category=self.laptops)
        menu = self.menu()
        self.assertEqual(re.findall(r'href="([^"]+)"', menu),
                         ["/category/electronics/", "/category/laptops/"])
        tree = Category.objects.tree()
        self.assertEqual([(c.name, c.live_count) for c in tree], [("Electronics", 1)])

    def test_aria_attributes(self):
        make_product(category=self.laptops)
        make_product(category=Category.objects.get(slug="beauty"))
        menu = self.menu()
        self.assertIn('<button type="button" class="nav-link dropdown-toggle" '
                      'aria-expanded="false" aria-haspopup="true" '
                      'aria-controls="category-menu">Categories</button>', menu)
        sub = f"subcategories-{self.electronics.pk}"
        self.assertIn(f'aria-expanded="false" aria-haspopup="true" aria-controls="{sub}" '
                      'aria-label="Electronics subcategories"', menu)
        for element in ("category-menu", sub):
            self.assertIn(f'id="{element}"', menu)
        self.assertEqual(menu.count("cm-cat-more"), 1)  # none for Beauty
        self.assertEqual(menu.count("electronics.svg"), 2)  # the child borrows it

    def test_hidden_categories_are_left_out(self):
        make_product(category=self.laptops)
        Category.objects.filter(pk=self.laptops.pk).update(is_active=False)
        self.assertNotIn("/category/", self.menu())
        Category.objects.filter(pk=self.laptops.pk).update(is_active=True)
        Category.objects.filter(pk=self.electronics.pk).update(is_active=False)
        self.assertNotIn("/category/", self.menu())

    def test_one_query_for_any_number_of_categories(self):
        def queries():
            with CaptureQueriesContext(connection) as captured:
                self.menu()
            return len(captured)

        make_product(category=self.laptops)
        self.menu()  # the first visit also starts a session
        before = queries()
        for n in range(5):
            make_product(category=child(f"Sub {n}", self.electronics))
        self.assertEqual(queries(), before)
