"""Fonts, toasts and the markup the design relies on."""

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .factories import make_listing, make_product, make_user

CSS = (settings.BASE_DIR / "static/css/campusmart.css").read_text()


class FontTests(SimpleTestCase):
    def test_inter_is_the_only_font(self):
        page = (settings.BASE_DIR / "templates/base.html").read_text()
        self.assertEqual(page.count("fonts.googleapis.com/css2"), 1)
        self.assertIn("family=Inter:wght@400;500;600;700&amp;display=swap", page)
        self.assertEqual(page.count('rel="preconnect"'), 2)
        self.assertIn('--cm-font: "Inter", system-ui', CSS)
        self.assertIn("--bs-body-font-family: var(--cm-font)", CSS)
        self.assertNotIn("Jakarta", CSS + page)
        self.assertNotIn("font-family:", CSS.replace("-font-family:", ""))

    def test_shadows_come_from_the_three_levels(self):
        for line in CSS.splitlines():
            if "box-shadow:" in line and "--bs-box-shadow" not in line:
                value = line.split("box-shadow:", 1)[1]
                self.assertRegex(value, r"var\(--cm-shadow-|none|0 0 0 2px|\.2s ease")


class ToastTests(TestCase):
    def test_messages_are_toasts(self):
        product = make_product("Pen")
        r = self.client.post(reverse("cart:add", args=[product.pk]), follow=True)
        self.assertContains(r, "cm-toast-success")
        r = self.client.post("/auth/password-reset/", {"email": "x@y.in"}, follow=True)
        self.assertContains(r, "cm-toast-info")

    def test_errors_are_announced(self):
        self.client.force_login(make_user())
        seller = make_user()
        make_listing(seller)
        r = self.client.post(reverse("chat:thread", args=[seller.pk]),
                             {"text": ""}, follow=True)
        self.assertContains(r, 'cm-toast-danger" role="alert"')


class ProductPageBarTests(TestCase):
    def test_bar_has_the_right_actions(self):
        seller = make_user()
        listing = make_listing(seller)
        url = listing.get_absolute_url()
        r = self.client.get(url)
        self.assertContains(r, "cm-action-bar", count=1)
        self.assertContains(r, "Add to cart")
        self.assertContains(r, "Chat with seller")
        self.client.force_login(seller)
        r = self.client.get(url)
        self.assertContains(r, "Edit listing")
        self.assertNotContains(r, "Chat with seller")

    def test_no_empty_bar(self):
        sold_out = make_product(stock=0)
        self.assertNotContains(self.client.get(sold_out.get_absolute_url()), "cm-action-bar")
