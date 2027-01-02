"""Likes, share links and link previews."""

import re
from decimal import Decimal
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.contrib.staticfiles import finders
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from store.models import Like, Product

from .factories import image_file, make_category, make_listing, make_product, make_user

AJAX = {"headers": {"x-requested-with": "XMLHttpRequest"}}
SITE = "https://shop.example"


class LikeTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.product = make_listing(make_user())
        self.url = reverse("store:like", args=[self.product.pk])

    def test_toggle(self):
        self.client.force_login(self.user)
        make_user().likes.create(product=self.product)
        self.assertEqual(self.client.post(self.url, **AJAX).json(),
                         {"liked": True, "count": 2})
        self.assertEqual(self.client.post(self.url, **AJAX).json(),
                         {"liked": False, "count": 1})

    def test_normal_form_returns_to_the_page_it_came_from(self):
        self.client.force_login(self.user)
        r = self.client.post(self.url, {"next": "/shop/?page=1"})
        self.assertRedirects(r, "/shop/?page=1")
        self.assertEqual(Like.objects.get().user, self.user)
        r = self.client.post(self.url, {"next": "https://evil.example/"})
        self.assertRedirects(r, self.product.get_absolute_url())

    def test_one_like_per_student(self):
        Like.objects.create(user=self.user, product=self.product)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Like.objects.create(user=self.user, product=self.product)

    def test_anonymous_goes_to_login_and_back(self):
        login = "/auth/login/?next=/shop/%3Fsort%3Ddiscount"
        r = self.client.post(self.url, {"next": "/shop/?sort=discount"})
        self.assertRedirects(r, login)
        r = self.client.post(self.url, {"next": "/shop/?sort=discount"}, **AJAX)
        self.assertEqual((r.status_code, r.json()), (401, {"login": login}))
        self.assertFalse(Like.objects.exists())

    def test_own_listing_cannot_be_liked(self):
        self.client.force_login(self.product.seller)
        self.assertEqual(self.client.post(self.url, **AJAX).status_code, 403)
        r = self.client.post(self.url, follow=True)
        self.assertContains(r, "You can&#x27;t like your own listing.")
        self.assertFalse(Like.objects.exists())
        self.assertNotContains(self.client.get(reverse("store:shop")), self.url)

    def test_needs_post_and_csrf(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        strict = self.client_class(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post(self.url).status_code, 403)

    def test_hidden_listing_can_be_unliked_but_not_liked(self):
        Product.objects.update(status="pending")
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url).status_code, 404)
        Like.objects.create(user=self.user, product=self.product)
        self.assertEqual(self.client.post(self.url, **AJAX).json()["count"], 0)

    def test_thirty_a_minute_per_user(self):
        self.client.force_login(self.user)
        for _ in range(30):
            self.assertEqual(self.client.post(self.url, **AJAX).status_code, 200)
        r = self.client.post(self.url, **AJAX)
        self.assertEqual(r.status_code, 429)
        self.assertIn("too quickly", r.json()["error"])
        self.client.force_login(make_user())
        self.assertEqual(self.client.post(self.url, **AJAX).status_code, 200)

    def test_pages_show_count_and_own_state_but_no_names(self):
        fan = make_user(first_name="Zubeida", last_name="Khan")
        fan.likes.create(product=self.product)
        for url in (reverse("store:shop"), self.product.get_absolute_url()):
            r = self.client.get(url)
            self.assertContains(r, f'aria-label="Like {self.product.name}, 1 like"')
            self.assertContains(r, 'aria-pressed="false"')
            self.assertNotContains(r, "Zubeida")
        self.client.force_login(fan)
        self.assertContains(self.client.get(url), 'aria-pressed="true"')

    def test_liked_page(self):
        self.assertRedirects(self.client.get("/liked/"), "/auth/login/?next=/liked/")
        seller, other = make_user(), make_user()
        first, second, sold, hidden = [
            make_listing(seller, name=n, **extra) for n, extra in [
                ("First", {}), ("Second", {}), ("Sold One", {"stock": 0}),
                ("Hidden One", {"status": "rejected"})]]
        for product in (first, second, sold, hidden):
            other.likes.create(product=product)
            self.user.likes.create(product=product)
        other.likes.create(product=self.product)
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/"), 'href="/liked/"')
        r = self.client.get("/liked/")
        self.assertEqual(list(r.context["page"]), [sold, second, first])
        self.assertContains(r, "Out of stock", count=1)
        self.assertEqual(list(r.context["unavailable"]), [hidden])
        self.assertContains(r, 'Hidden One <span class="badge text-bg-secondary">')
        self.assertNotContains(r, hidden.get_absolute_url())


@override_settings(SITE_URL=SITE)
class SharingTests(TestCase):
    def setUp(self):
        self.seller = make_user(email="seller.private@college.edu")
        self.product = make_listing(
            self.seller, name="Lamp & Shade", price="1199", actual_price=Decimal("1999"),
            description="Mail me: seller.private@college.edu", image=image_file())
        self.link = SITE + self.product.get_absolute_url()

    def meta(self, response):
        found = re.findall(r'<meta (?:property|name)="([^"]+)" content="([^"]*)">',
                           response.content.decode())
        return dict(found)

    def test_links_use_site_url(self):
        for url in (reverse("store:shop"), self.product.get_absolute_url()):
            html = self.client.get(url).content.decode()
            self.assertIn(f'data-url="{self.link}"', html)
            address = re.search(r'href="(https://wa\.me/[^"]+)"', html)[1]
            text = parse_qs(urlsplit(address.replace("&amp;", "&")).query)["text"]
            self.assertEqual(
                text, [f"Lamp & Shade for ₹1,199 on CampusMart\n{self.link}"])
            address = re.search(r'data-telegram="([^"]+)"', html)[1]
            self.assertEqual(
                parse_qs(urlsplit(address.replace("&amp;", "&")).query)["url"], [self.link])

    def test_product_preview(self):
        r = self.client.get(self.product.get_absolute_url())
        meta = self.meta(r)
        self.assertEqual(meta["og:type"], "product")
        self.assertEqual(meta["og:title"], "Lamp &amp; Shade")
        self.assertEqual(meta["og:description"],
                         "₹1,199 (40% off) · Good · Buy it on CampusMart")
        self.assertEqual(meta["og:url"], self.link)
        self.assertEqual(meta["og:image"], SITE + self.product.image.url)
        self.assertEqual(meta["twitter:image"], meta["og:image"])
        self.assertEqual(meta["product:price:amount"], "1199.00")
        self.assertFalse([v for v in meta.values() if "@" in v])

    def test_photo_on_another_host_keeps_its_address(self):
        with mock.patch("django.core.files.storage.FileSystemStorage.url",
                        return_value="https://blob.example/a.jpg"):
            r = self.client.get(self.product.get_absolute_url())
        self.assertEqual(self.meta(r)["og:image"], "https://blob.example/a.jpg")

    def test_defaults_elsewhere(self):
        self.assertTrue(finders.find("img/og-default.png"))
        for url in ("/", "/shop/", "/terms/", make_product().get_absolute_url()):
            meta = self.meta(self.client.get(url))
            self.assertEqual(meta["og:image"], SITE + "/static/img/og-default.png")
            self.assertEqual(meta["og:url"], SITE + url)


class CardPhotoTests(TestCase):
    def test_photo_list_only_with_several_photos(self):
        category = make_category()
        make_product("One", category=category, image=image_file())
        make_product("None", category=category)
        r = self.client.get(category.get_absolute_url())
        for markup in ("data-card-photos", "cm-dots", "cm-card-photos"):
            self.assertNotContains(r, markup)
        product = make_product("Two", category=category, image=image_file())
        last = product.photos.create(image=image_file(), order=2)
        middle = product.photos.create(image=image_file(), order=1)
        r = self.client.get(category.get_absolute_url())
        urls = ", ".join(f"&quot;{p.image.url}&quot;" for p in (product, middle, last))
        self.assertContains(r, f'data-card-photos="[{urls}]"', count=1)
        self.assertContains(r, '<span class="cm-dots" aria-hidden="true">'
                               '<i class="on"></i><i></i><i></i></span>', count=1)
        # The others are only named, not loaded with the page.
        self.assertNotContains(r, f'src="{middle.image.url}"')

    def test_cards_need_no_extra_queries(self):
        category = make_category()

        def add():
            p = make_listing(make_user(), category=category, image=image_file())
            p.photos.create(image=image_file(), order=1)

        add()
        self.client.force_login(make_user())
        url = category.get_absolute_url()
        self.client.get(url)  # the first visit also starts a session
        before = self.queries(url)
        for _ in range(4):
            add()
        self.assertEqual(self.queries(url), before)

    def queries(self, url):
        with CaptureQueriesContext(connection) as captured:
            self.client.get(url)
        return len(captured)
