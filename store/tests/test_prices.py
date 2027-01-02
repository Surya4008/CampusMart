"""Actual price, current price, discounts and how prices are written."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from store.models import Product
from store.money import rupees

from .factories import (
    image_file, make_admin, make_category, make_listing, make_product, make_user,
)
from .test_seller import listing_data


class RupeesTests(SimpleTestCase):
    def test_indian_grouping(self):
        for amount, text in [
            ("0", "₹0"), ("999", "₹999"), ("1199", "₹1,199"), ("119999", "₹1,19,999"),
            ("12345678.5", "₹1,23,45,678.50"), ("10.05", "₹10.05"), ("-1500", "-₹1,500"),
        ]:
            self.assertEqual(rupees(Decimal(amount)), text)


class DiscountTests(SimpleTestCase):
    def percent(self, actual, current):
        return Product(actual_price=actual and Decimal(actual),
                       price=Decimal(current)).discount_percent

    def test_rounds_down(self):
        for actual, current, percent in [
            ("1999", "1199", 40), ("300", "200", 33), ("3", "1", 66),
            ("1000", "0.01", 99), ("100", "99", 1), ("100", "99.01", 0),
            ("100", "100", 0), (None, "100", 0), ("0.03", "0.01", 66),
        ]:
            self.assertEqual(self.percent(actual, current), percent, (actual, current))

    def test_flag_above_ninety_percent_only(self):
        for current, flagged in [("100", False), ("99.99", True), ("500", False)]:
            product = Product(actual_price=Decimal("1000"), price=Decimal(current))
            self.assertEqual(product.has_suspicious_price, flagged)
        self.assertFalse(Product(price=Decimal("1")).has_suspicious_price)


class PriceFormTests(TestCase):
    def setUp(self):
        self.seller = make_user()
        self.client.force_login(self.seller)
        self.category = make_category()
        self.url = reverse("seller:product_create")

    def post(self, url=None, **prices):
        return self.client.post(url or self.url, listing_data(self.category, **prices))

    def test_invalid_prices_are_refused(self):
        for prices, field in [
            ({"actual_price": "100", "price": "100.01"}, "price"),
            ({"actual_price": ""}, "actual_price"), ({"price": ""}, "price"),
            ({"actual_price": "0"}, "actual_price"), ({"actual_price": "-5"}, "actual_price"),
            ({"price": "0"}, "price"), ({"price": "-5"}, "price"),
            ({"price": "abc"}, "price"),
        ]:
            r = self.post(**prices)
            self.assertIn(field, r.context["form"].errors, prices)
        self.assertFalse(Product.objects.exists())

    def test_equal_prices_are_fine_and_browser_discount_is_ignored(self):
        self.post(actual_price="100", price="100", discount_percent="75")
        self.assertEqual(Product.objects.get().discount_percent, 0)

    def test_old_listing_needs_an_actual_price_when_edited(self):
        product = make_listing(self.seller, category=self.category, image=image_file())
        url = reverse("seller:product_edit", args=[product.pk])
        self.assertIn("actual_price",
                      self.post(url, actual_price="").context["form"].errors)
        self.assertRedirects(self.post(url), reverse("seller:dashboard"))

    def test_rule_holds_outside_the_form(self):
        product = make_product(price="100")
        product.actual_price = Decimal("50")
        with self.assertRaises(ValidationError):
            product.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            product.save()


class PriceDisplayTests(TestCase):
    SPOKEN = "Original price ₹1,999, now ₹1,199, 40% off"

    def test_card_and_product_page(self):
        product = make_product(actual_price=Decimal("1999"), price="1199")
        for url in (reverse("store:shop"), product.get_absolute_url()):
            r = self.client.get(url)
            self.assertContains(r, f'<span class="visually-hidden">{self.SPOKEN}</span>')
            self.assertContains(
                r, '<del class="cm-actual" aria-hidden="true">₹1,999</del>')
            self.assertContains(
                r, '<span class="cm-discount" aria-hidden="true">40% off</span>')
            self.assertContains(r, '<span class="cm-price" aria-hidden="true">₹1,199</span>')

    def test_no_discount_shows_only_the_price(self):
        for actual in (None, Decimal("100"), Decimal("100.50")):
            product = make_product(actual_price=actual, price="100")
            r = self.client.get(product.get_absolute_url())
            self.assertContains(r, '<span class="cm-price">₹100</span>')
            self.assertNotContains(r, "<del")
            self.assertNotContains(r, "% off")


class DiscountSortTests(TestCase):
    def test_biggest_discount_first(self):
        category = make_category()
        for name, actual, price, stock in [
            ("none", None, "10", 1), ("half", "100", "50", 1), ("tenth", "5000", "4500", 1),
            ("most", "10", "2", 1), ("gone", "100", "1", 0), ("same", "70", "70", 1),
        ]:
            make_product(name, category=category, price=price, stock=stock,
                         actual_price=actual and Decimal(actual))
        for url in (reverse("store:shop"), category.get_absolute_url(),
                    reverse("store:search") + "?q="):
            r = self.client.get(url, {"sort": "discount", "category": category.slug})
            self.assertContains(r, "Biggest discount")
            names = [p.name for p in r.context["page"]]
            self.assertEqual(names, ["most", "half", "tenth", "same", "none", "gone"])


class PriceAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(make_admin())
        self.fake = make_listing(make_user(), status="pending", name="Fake",
                                 actual_price=Decimal("9999"), price="100")
        self.fine = make_product("Fine", actual_price=Decimal("1000"), price="100")

    def test_suspicious_price_is_flagged(self):
        url = reverse("admin:store_product_changelist")
        self.assertContains(self.client.get(url), "is the actual price real?", count=1)
        r = self.client.get(url, {"price_check": "suspicious"})
        self.assertEqual(list(r.context["cl"].queryset), [self.fake])
        r = self.client.get(reverse("admin:store_product_change", args=[self.fake.pk]))
        self.assertContains(r, "98% off: is the actual price real?")

    def test_price_edited_in_the_list_cannot_pass_the_actual_price(self):
        data = {"form-TOTAL_FORMS": 1, "form-INITIAL_FORMS": 1, "_save": "Save",
                "form-0-id": self.fine.pk, "form-0-price": "1001", "form-0-stock": 1}
        r = self.client.post(
            reverse("admin:store_product_changelist") + "?q=Fine", data)
        self.assertContains(r, "can&#x27;t be more than the actual price (₹1,000)")
