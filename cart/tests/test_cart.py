from decimal import Decimal

from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory, TestCase
from django.urls import reverse

from cart.cart import MAX_QUANTITY_PER_ITEM, Cart
from store.models import Product
from store.tests.factories import make_product, make_user


class CartUnitTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().get("/")
        self.request.session = SessionStore()
        self.cart = Cart(self.request)
        self.pen = make_product("Pen", price="10.50", stock=10)
        self.book = make_product("Book", price="250.00", stock=3)

    def test_starts_empty(self):
        self.assertEqual(len(self.cart), 0)
        self.assertTrue(self.cart.is_empty)
        self.assertEqual(self.cart.total, Decimal("0"))

    def test_add_and_accumulate(self):
        self.cart.add(self.pen)
        self.cart.add(self.pen, 2)
        self.assertEqual(self.cart.quantity_of(self.pen), 3)
        self.assertEqual(len(self.cart), 3)

    def test_add_respects_stock(self):
        self.assertEqual(self.cart.add(self.book, 10), 3)

    def test_add_respects_per_item_cap(self):
        big = make_product(stock=500)
        self.assertEqual(self.cart.add(big, 100), MAX_QUANTITY_PER_ITEM)

    def test_set_and_set_zero_removes(self):
        self.cart.add(self.pen, 5)
        self.cart.set(self.pen, 2)
        self.assertEqual(self.cart.quantity_of(self.pen), 2)
        self.cart.set(self.pen, 0)
        self.assertEqual(self.cart.quantity_of(self.pen), 0)
        self.assertNotIn(str(self.pen.pk), self.cart.cart)

    def test_remove_and_clear(self):
        self.cart.add(self.pen)
        self.cart.add(self.book)
        self.cart.remove(self.pen)
        self.assertEqual(len(self.cart), 1)
        self.cart.clear()
        self.assertEqual(len(self.cart), 0)
        self.assertEqual(self.request.session["cart"], {})

    def test_line_totals_and_grand_total(self):
        self.cart.add(self.pen, 3)  # 31.50
        self.cart.add(self.book, 2)  # 500.00
        rows = {r["product"].name: r for r in self.cart.items()}
        self.assertEqual(rows["Pen"]["total"], Decimal("31.50"))
        self.assertEqual(self.cart.total, Decimal("531.50"))

    def test_persists_in_session(self):
        self.cart.add(self.pen, 2)
        again = Cart(self.request)
        self.assertEqual(again.quantity_of(self.pen), 2)

    def test_prunes_items_no_longer_public(self):
        self.cart.add(self.pen)
        self.cart.add(self.book)
        Product.objects.filter(pk=self.book.pk).update(available=False)
        names = [r["product"].name for r in self.cart.items()]
        self.assertEqual(names, ["Pen"])
        self.assertEqual(len(self.cart), 1)

    def test_prunes_deleted_products(self):
        self.cart.add(self.pen)
        self.pen.delete()
        self.assertEqual(self.cart.items(), [])

    def test_corrupt_session_value_reset(self):
        self.request.session["cart"] = "garbage"
        self.assertEqual(len(Cart(self.request)), 0)


class CartViewTests(TestCase):
    def setUp(self):
        self.pen = make_product("Pen", price="20.00", stock=5)

    def add(self, product, qty=1, **headers):
        return self.client.post(reverse("cart:add", args=[product.pk]),
                                {"quantity": qty}, **headers)

    def test_add_redirects_with_flash(self):
        r = self.add(self.pen, 2, follow=True)
        self.assertContains(r, "Added “Pen” to your cart.")
        self.assertEqual(self.client.session["cart"], {str(self.pen.pk): 2})

    def test_add_requires_post(self):
        r = self.client.get(reverse("cart:add", args=[self.pen.pk]))
        self.assertEqual(r.status_code, 405)

    def test_ajax_add_returns_live_count(self):
        self.add(self.pen, 1)
        r = self.add(self.pen, 2, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["cart_count"], 3)
        self.assertEqual(r.json()["cart_total"], "60.00")

    def test_badge_shows_count(self):
        self.add(self.pen, 2)
        r = self.client.get("/")
        self.assertEqual(r.context["cart_count"], 2)

    def test_cannot_add_pending_listing(self):
        pending = make_product(seller=make_user())
        self.assertEqual(self.add(pending).status_code, 404)

    def test_cannot_add_out_of_stock(self):
        gone = make_product(stock=0)
        r = self.add(gone, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])

    def test_cannot_buy_own_listing(self):
        seller = make_user()
        mine = make_product(seller=seller, status="approved")
        self.client.force_login(seller)
        r = self.add(mine, follow=True)
        self.assertContains(r, "buy your own listing.")
        self.assertEqual(self.client.session.get("cart", {}), {})

    def test_update_quantity(self):
        self.add(self.pen, 1)
        self.client.post(reverse("cart:update", args=[self.pen.pk]), {"quantity": 4})
        self.assertEqual(self.client.session["cart"][str(self.pen.pk)], 4)

    def test_update_to_zero_removes(self):
        self.add(self.pen, 1)
        self.client.post(reverse("cart:update", args=[self.pen.pk]), {"quantity": 0})
        self.assertEqual(self.client.session["cart"], {})

    def test_remove_and_clear(self):
        other = make_product(stock=5)
        self.add(self.pen)
        self.add(other)
        self.client.post(reverse("cart:remove", args=[self.pen.pk]))
        self.assertEqual(list(self.client.session["cart"]), [str(other.pk)])
        r = self.client.post(reverse("cart:clear"), follow=True)
        self.assertContains(r, "Your cart is now empty.")
        self.assertEqual(self.client.session["cart"], {})

    def test_cart_page_shows_totals(self):
        self.add(self.pen, 3)
        r = self.client.get(reverse("cart:detail"))
        self.assertContains(r, "₹60.00")

    def test_unsafe_next_is_ignored(self):
        r = self.client.post(reverse("cart:add", args=[self.pen.pk]),
                             {"quantity": 1, "next": "https://evil.example/"})
        self.assertRedirects(r, reverse("cart:detail"))

    def test_safe_next_is_followed(self):
        r = self.client.post(reverse("cart:add", args=[self.pen.pk]),
                             {"quantity": 1, "next": "/category/x/"})
        self.assertEqual(r["Location"], "/category/x/")
