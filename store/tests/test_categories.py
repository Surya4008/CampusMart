"""Category icons, rules, old addresses, reports and the home page headline."""

import importlib
import re
from contextlib import redirect_stdout
from io import StringIO

from django.apps import apps as live_apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from store.models import CATEGORY_ICONS, Category, Product, Report

from .factories import make_admin, make_category, make_listing, make_product, make_user

migration = importlib.import_module("store.migrations.0011_update_categories")
ICON_DIR = settings.BASE_DIR / "static/img/categories"


def run_migration():
    out = StringIO()
    with redirect_stdout(out):
        migration.forwards(live_apps, None)
    return out.getvalue()


class CategoryMigrationTests(TestCase):
    """Runs the migration over rows shaped like the live site's."""

    def old(self, name, slug):
        category = Category.objects.create(name=name, slug=slug)
        Category.objects.filter(pk=category.pk).update(icon="")
        return category

    def test_renames_and_keeps_products(self):
        rows = [(self.old("Sports & Fitness", "sports-fitness"), "Sports", "sports"),
                (self.old("Textbooks", "textbooks"), "Books", "books")]
        products = [make_product(category=c) for c, _, _ in rows]
        run_migration()
        for (category, name, slug), product in zip(rows, products):
            category.refresh_from_db()
            product.refresh_from_db()
            self.assertEqual((category.name, category.slug, category.icon),
                             (name, slug, slug))
            self.assertEqual(product.category, category)

    def test_hospitality_products_move_and_it_is_only_hidden(self):
        hospitality = self.old("Hospitality", "hospitality")
        dorm = self.old("Dorm Essentials", "dorm-essentials")
        seller = make_user()
        moved = [make_product("Pillow", category=hospitality),
                 make_product("Waiting", category=hospitality, seller=seller)]
        out = run_migration()
        self.assertIn("Moved from Hospitality to Dorm Essentials: Pillow", out)
        for product in moved:
            product.refresh_from_db()
            self.assertEqual(product.category, dorm)
        self.assertEqual(moved[1].status, Product.Status.PENDING)
        hospitality.refresh_from_db()
        self.assertFalse(hospitality.is_active)

    def test_second_run_changes_nothing(self):
        for name, slug in [("Sports & Fitness", "sports-fitness"),
                           ("Hospitality", "hospitality"),
                           ("Dorm Essentials", "dorm-essentials")]:
            make_product(category=self.old(name, slug))

        def state():
            return (list(Category.objects.order_by("pk").values()),
                    list(Product.objects.order_by("pk").values()))

        run_migration()
        first = state()
        self.assertEqual(run_migration(), "")
        self.assertEqual(state(), first)

    def test_products_join_a_category_someone_already_made(self):
        old, books = self.old("Textbooks", "textbooks"), self.old("books", "books-2")
        product = make_product(category=old)
        run_migration()
        product.refresh_from_db()
        old.refresh_from_db()
        self.assertEqual((product.category, old.is_active), (books, False))

    def test_hospitality_stays_when_there_is_nowhere_to_move_it(self):
        hospitality = self.old("Hospitality", "hospitality")
        product = make_product(category=hospitality)
        run_migration()
        product.refresh_from_db()
        hospitality.refresh_from_db()
        self.assertEqual((product.category, hospitality.is_active), (hospitality, True))

    def test_new_categories_exist_with_icons(self):
        for name, slug in [("Beauty", "beauty"), ("Health & Wellness", "health-wellness"),
                           ("Mobiles", "mobiles"), ("Furniture", "furniture")]:
            category = Category.objects.get(slug=slug)
            self.assertEqual((category.name, category.icon, category.is_active),
                             (name, slug, True))

    def test_rule_written_by_an_admin_is_kept(self):
        Category.objects.filter(slug="beauty").update(selling_rule="Mine")
        run_migration()
        self.assertEqual(Category.objects.get(slug="beauty").selling_rule, "Mine")


class OldAddressTests(TestCase):
    def test_permanent_redirects_keep_the_filters(self):
        for name in ("Sports", "Books", "Dorm Essentials"):
            make_category(name)
        Category.objects.create(name="Hospitality", slug="hospitality", is_active=False)
        for old, new in [("sports-fitness", "sports"), ("textbooks", "books"),
                         ("hospitality", "dorm-essentials")]:
            r = self.client.get(f"/category/{old}/")
            self.assertRedirects(r, f"/category/{new}/", status_code=301)
            r = self.client.get(f"/category/{old}/?sort=price_asc&page=2")
            self.assertEqual(r["Location"], f"/category/{new}/?sort=price_asc&page=2")

    def test_not_found_without_a_new_category(self):
        self.assertEqual(self.client.get("/category/textbooks/").status_code, 404)


class IconTests(SimpleTestCase):
    def test_choices_match_the_files(self):
        self.assertEqual(sorted(p.stem for p in ICON_DIR.glob("*")),
                         sorted(CATEGORY_ICONS))

    def test_one_style_and_no_scripts(self):
        opening = set()
        for path in ICON_DIR.glob("*.svg"):
            svg = path.read_text()
            opening.add(re.match(r"<svg[^>]*>", svg)[0])
            self.assertNotRegex(svg, r"(?i)<script|\son\w+=|href|<style")
        self.assertEqual(len(opening), 1)
        for part in ('viewBox="0 0 24 24"', 'stroke="currentColor"', 'stroke-width="1.75"',
                     'stroke-linecap="round"', 'stroke-linejoin="round"'):
            self.assertIn(part, opening.copy().pop())


class IconDisplayTests(TestCase):
    ICON = ("""style="--cm-icon: url('/static/img/categories/furniture.svg')" """
            'aria-hidden="true"></span>')

    def test_icon_and_name_in_menu_chips_and_header(self):
        make_product(category=Category.objects.get(slug="furniture"))
        home = self.client.get("/")
        self.assertContains(home, self.ICON + "Furniture", count=2)  # menu and chip
        page = self.client.get("/category/furniture/")
        self.assertContains(page, self.ICON + "Furniture</h1>")

    def test_category_without_icon_still_works(self):
        category = make_category("Odds and Ends")
        self.assertEqual(category.icon, "")
        r = self.client.get(category.get_absolute_url())
        self.assertContains(r, ">Odds and Ends</h1>")

    def test_only_listed_icons_are_accepted(self):
        category = make_category()
        category.icon = "../../evil"
        with self.assertRaises(ValidationError):
            category.full_clean()

    def test_admin_chooses_an_icon_and_cannot_upload_one(self):
        self.client.force_login(make_admin())
        r = self.client.get(reverse("admin:store_category_add"))
        self.assertContains(r, '<option value="furniture">Furniture</option>')
        self.assertNotContains(r, 'type="file"')


class SellingRuleTests(TestCase):
    def test_sell_form_has_each_rule_tied_to_its_category(self):
        self.client.force_login(make_user())
        r = self.client.get(reverse("seller:product_create"))
        health = Category.objects.get(slug="health-wellness")
        beauty = Category.objects.get(slug="beauty")
        self.assertContains(r, f'data-rule-for="{health.pk}"><strong>Health &amp; '
                               "Wellness:</strong> Medicines are not allowed")
        self.assertContains(r, f'data-rule-for="{beauty.pk}"')
        self.assertContains(r, "new or sealed")
        self.assertContains(r, "data-rule-for", count=2)
        self.assertContains(r, 'aria-describedby="id_category_helptext"')
        self.assertContains(r, 'id="id_category_helptext"')

    def test_rule_is_escaped(self):
        Category.objects.filter(slug="beauty").update(selling_rule="<b>x</b>")
        self.client.force_login(make_user())
        self.assertNotContains(
            self.client.get(reverse("seller:product_create")), "<b>x</b>")

    def test_terms_faq_and_moderation_page_show_the_rule(self):
        self.assertContains(self.client.get("/terms/"), "Medicines may not be sold")
        self.assertContains(self.client.get("/faq/"), "sell medicines of any kind")
        product = make_listing(make_user(), status="pending",
                               category=Category.objects.get(slug="health-wellness"))
        self.client.force_login(make_admin())
        self.assertContains(
            self.client.get(reverse("admin:store_product_change", args=[product.pk])),
            "Medicines are not allowed")


class ReportTests(TestCase):
    def setUp(self):
        self.seller, self.student = make_user(), make_user()
        self.product = make_listing(self.seller)
        self.url = reverse("store:report", args=[self.product.slug])

    def test_report_medicine(self):
        self.client.force_login(self.student)
        self.assertContains(self.client.get(self.product.get_absolute_url()), self.url)
        self.assertContains(self.client.get(self.url), "Prohibited item: medicine")
        r = self.client.post(self.url, {"reason": "medicine"}, follow=True)
        self.assertContains(r, "An admin will look at this listing")
        report = Report.objects.get()
        self.assertEqual((report.product, report.reporter, report.reason, report.resolved),
                         (self.product, self.student, "medicine", False))
        r = self.client.post(self.url, {"reason": "scam"}, follow=True)
        self.assertContains(r, "already reported")
        self.assertEqual(Report.objects.get().reason, "medicine")

    def test_login_needed(self):
        for r in (self.client.get(self.url), self.client.post(self.url)):
            self.assertRedirects(r, f"/auth/login/?next={self.url}")

    def test_own_and_hidden_listings_cannot_be_reported(self):
        self.client.force_login(self.seller)
        self.assertNotContains(self.client.get(self.product.get_absolute_url()), self.url)
        self.assertEqual(self.client.post(self.url, {"reason": "scam"}).status_code, 404)
        hidden = make_listing(self.seller, status="pending")
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(reverse("store:report", args=[hidden.slug])).status_code, 404)
        self.assertFalse(Report.objects.exists())

    def test_invalid_reports(self):
        self.client.force_login(self.student)
        for data in ({}, {"reason": "nonsense"}, {"reason": "other"},
                     {"reason": "scam", "details": "x" * 1001}):
            self.assertEqual(self.client.post(self.url, data).status_code, 200)
        self.assertFalse(Report.objects.exists())

    def test_admin_list(self):
        Report.objects.create(product=self.product, reporter=self.student, reason="medicine")
        self.client.force_login(make_admin())
        r = self.client.get(reverse("admin:store_report_changelist"))
        self.assertContains(r, "Prohibited item: medicine")


class HeroTests(TestCase):
    def test_new_headline_replaces_the_old_text(self):
        r = self.client.get("/")
        self.assertContains(r, "Everything campus life needs.</h1>")
        for old in ("Your campus marketplace", "second-hand bargains", "textbooks"):
            self.assertNotContains(r, old)
        for kept in ("Start shopping", "Sell an item", 'name="q"'):
            self.assertContains(r, kept)
