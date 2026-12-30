"""Sorting and filtering, which the shop, category and search pages share."""

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .factories import make_category, make_product, make_user


class BrowseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.books = make_category("Books")
        cls.gadgets = make_category("Gadgets")
        make_product("item cheap", category=cls.books, price="50", condition="fair")
        make_product("item mid", category=cls.books, price="100", condition="new")
        make_product("item gone", category=cls.books, price="70", stock=0)
        make_product("item phone", category=cls.gadgets, price="900", condition="new")
        make_product("item hidden", category=cls.books, seller=make_user())
        cls.pages = {
            "shop": reverse("store:shop"),
            "search": reverse("store:search") + "?q=item",
            "category": cls.books.get_absolute_url(),
        }

    def names(self, where, **params):
        url = self.pages[where]
        query = "&".join(f"{k}={v}" for k, v in params.items())
        r = self.client.get(url + ("&" if "?" in url else "?") + query)
        self.assertEqual(r.status_code, 200)
        return [p.name.removeprefix("item ") for p in r.context["page"]]

    def assertBooks(self, expected, **params):
        """Same result on all three pages (phone is filtered out by category)."""
        for page in ("shop", "search"):
            with self.subTest(page=page):
                self.assertEqual(self.names(page, category="books", **params), expected)
        with self.subTest(page="category"):
            self.assertEqual(self.names("category", **params), expected)

    def test_sorting(self):
        self.assertBooks(["mid", "cheap", "gone"])
        self.assertBooks(["cheap", "mid", "gone"], sort="price_asc")
        self.assertBooks(["mid", "cheap", "gone"], sort="price_desc")
        self.assertEqual(self.names("shop", sort="price_desc")[0], "phone")

    def test_filters(self):
        self.assertBooks(["mid"], condition="new")
        self.assertBooks(["cheap", "gone"], max_price="70")
        self.assertBooks(["mid"], min_price="70.01")
        self.assertBooks(["mid", "cheap"], in_stock="on")
        self.assertBooks(["cheap"], min_price="10", max_price="99", in_stock="on")
        self.assertBooks([], min_price="200", max_price="100")

    def test_invalid_values_are_ignored(self):
        for bad in ({"min_price": "abc"}, {"max_price": "-5"}, {"min_price": "NaN"},
                    {"max_price": "1e999"}, {"condition": "mint"}, {"sort": "id;drop"},
                    {"page": "zzz"}, {"page": "999"}, {"condition": "%00"}):
            with self.subTest(bad):
                self.assertBooks(["mid", "cheap", "gone"], **bad)
        self.assertEqual(len(self.names("shop", category="nope")), 4)

    def test_one_bad_value_does_not_disable_the_others(self):
        self.assertBooks(["mid"], min_price="abc", condition="new")

    def test_form_shows_only_applied_values(self):
        r = self.client.get(self.pages["shop"], {"min_price": "abc", "max_price": "80"})
        self.assertNotContains(r, 'value="abc"')
        self.assertContains(r, 'value="80"')

    def test_pagination_keeps_filters(self):
        for i in range(13):
            make_product(f"item extra{i}", category=self.books, price="10")
        for url in self.pages.values():
            r = self.client.get(url, query_params={"q": "item", "max_price": "10",
                                                   "sort": "price_asc"})
            self.assertEqual(r.context["page"].paginator.num_pages, 2)
            self.assertContains(r, "max_price=10&amp;sort=price_asc&amp;page=2")

    def test_filters_alone_are_a_search(self):
        r = self.client.get(reverse("store:search"), {"condition": "fair"})
        self.assertEqual([p.name for p in r.context["page"]], ["item cheap"])

    def test_query_count_does_not_grow_with_products(self):
        url = self.pages["shop"]

        def count():
            with CaptureQueriesContext(connection) as queries:
                self.client.get(url)
            return len(queries)

        count()  # the first visit also creates the session
        before = count()
        for _ in range(6):
            make_product(category=self.books, seller=make_user(), status="approved")
        self.assertEqual(count(), before)
