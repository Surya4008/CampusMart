from decimal import Decimal
from unittest import mock

from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from orders.models import Order, OrderItem
from store.models import Product
from store.tests.factories import make_product, make_user

SHIPPING = {
    "full_name": "Priya Sharma",
    "email": "priya@klu.ac.in",
    "address": "Room 214, Hostel B",
    "city": "Krishnankoil",
    "postal_code": "626126",
    "phone": "+91 98765 43210",
}


class CheckoutFlowTests(TestCase):
    def setUp(self):
        self.buyer = make_user("priya", first_name="Priya", last_name="Sharma")
        self.client.force_login(self.buyer)
        self.seller = make_user("seller1")
        self.lamp = make_product("Lamp", price="699.00", stock=5)
        self.book = make_product("Used Book", price="300.00", stock=1,
                                 seller=self.seller, status="approved")

    def fill_cart(self):
        self.client.post(reverse("cart:add", args=[self.lamp.pk]), {"quantity": 2})
        self.client.post(reverse("cart:add", args=[self.book.pk]), {"quantity": 1})

    def test_checkout_requires_login(self):
        self.client.logout()
        r = self.client.get(reverse("orders:checkout"))
        self.assertRedirects(r, "/auth/login/?next=/orders/checkout/")

    def test_empty_cart_redirects(self):
        r = self.client.get(reverse("orders:checkout"))
        self.assertRedirects(r, reverse("cart:detail"))

    def test_form_prefilled_from_profile(self):
        self.fill_cart()
        r = self.client.get(reverse("orders:checkout"))
        self.assertEqual(r.context["form"].initial["full_name"], "Priya Sharma")
        self.assertContains(r, "₹1,698.00")

    def test_successful_checkout(self):
        self.fill_cart()
        r = self.client.post(reverse("orders:checkout"), SHIPPING)
        order = Order.objects.get()
        self.assertRedirects(r, order.get_absolute_url())
        self.assertEqual(order.user, self.buyer)
        self.assertEqual(order.total, Decimal("1698.00"))
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.items.count(), 2)

    def test_snapshots_and_seller_recorded(self):
        self.fill_cart()
        self.client.post(reverse("orders:checkout"), SHIPPING)
        item = OrderItem.objects.get(product=self.book)
        self.assertEqual(item.product_name, "Used Book")
        self.assertEqual(item.unit_price, Decimal("300.00"))
        self.assertEqual(item.seller, self.seller)
        self.assertIsNone(OrderItem.objects.get(product=self.lamp).seller)

    def test_stock_decremented_and_cart_cleared(self):
        self.fill_cart()
        self.client.post(reverse("orders:checkout"), SHIPPING)
        self.lamp.refresh_from_db()
        self.book.refresh_from_db()
        self.assertEqual(self.lamp.stock, 3)
        self.assertEqual(self.book.stock, 0)
        self.assertEqual(self.client.session["cart"], {})

    def test_invalid_form_shows_errors(self):
        self.fill_cart()
        bad = dict(SHIPPING, phone="12", email="not-an-email")
        r = self.client.post(reverse("orders:checkout"), bad)
        self.assertEqual(r.status_code, 200)
        self.assertIn("phone", r.context["form"].errors)
        self.assertIn("email", r.context["form"].errors)
        self.assertFalse(Order.objects.exists())

    def test_insufficient_stock_rolls_back(self):
        self.fill_cart()
        Product.objects.filter(pk=self.lamp.pk).update(stock=1)
        r = self.client.post(reverse("orders:checkout"), SHIPPING, follow=True)
        self.assertContains(r, "Only 1 of “Lamp” left in stock.")
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderItem.objects.exists())
        self.book.refresh_from_db()
        self.assertEqual(self.book.stock, 1)  # untouched by the rollback

    def test_listing_unapproved_after_adding_is_dropped(self):
        self.fill_cart()
        Product.objects.filter(pk=self.book.pk).update(status="rejected")
        self.client.post(reverse("orders:checkout"), SHIPPING)
        order = Order.objects.get()
        self.assertEqual([i.product_name for i in order.items.all()], ["Lamp"])
        self.assertEqual(order.total, Decimal("1398.00"))


class OrderHistoryTests(TestCase):
    def setUp(self):
        self.buyer = make_user()
        self.product = make_product("Calculator", price="1150.00", stock=5)
        self.client.force_login(self.buyer)
        self.client.post(reverse("cart:add", args=[self.product.pk]), {"quantity": 2})
        self.client.post(reverse("orders:checkout"), SHIPPING)
        self.order = Order.objects.get()

    def test_order_list_row(self):
        r = self.client.get(reverse("orders:list"))
        self.assertContains(r, self.order.number)
        self.assertContains(r, "Calculator × 2")
        self.assertContains(r, "₹2,300.00")
        self.assertContains(r, "Pending")

    def test_order_list_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("orders:list")).status_code, 302)

    def test_order_detail(self):
        r = self.client.get(self.order.get_absolute_url())
        self.assertContains(r, "Priya Sharma")
        self.assertContains(r, "₹1,150.00")

    def test_other_users_order_is_404(self):
        self.client.force_login(make_user())
        for ref in (self.order.number, self.order.pk):
            r = self.client.get(f"/orders/{ref}/")
            self.assertEqual(r.status_code, 404)

    def test_owner_uses_number_not_database_id(self):
        self.assertEqual(self.order.get_absolute_url(), f"/orders/{self.order.number}/")
        self.assertEqual(self.client.get(f"/orders/{self.order.pk}/").status_code, 404)

    def test_anonymous_is_sent_to_login(self):
        self.client.logout()
        for ref in (self.order.number, self.order.pk):
            url = f"/orders/{ref}/"
            self.assertRedirects(self.client.get(url), f"/auth/login/?next={url}")

    def test_history_survives_product_edit_and_delete(self):
        self.product.name = "Renamed"
        self.product.price = Decimal("1.00")
        self.product.save()
        r = self.client.get(self.order.get_absolute_url())
        self.assertContains(r, "Calculator")
        self.assertContains(r, "₹1,150.00")
        self.product.delete()
        item = self.order.items.get()
        self.assertIsNone(item.product)
        self.assertContains(self.client.get(reverse("orders:list")), "Calculator × 2")

    def test_other_users_orders_not_listed(self):
        self.client.force_login(make_user())
        r = self.client.get(reverse("orders:list"))
        self.assertEqual(list(r.context["orders"]), [])
        self.assertNotContains(r, "Calculator × 2")


class OrderModelTests(TestCase):
    def test_line_total_recalculate_and_badge(self):
        order = Order.objects.create(user=make_user(), **SHIPPING)
        OrderItem.objects.create(order=order, product_name="A", unit_price="12.50",
                                 quantity=4)
        OrderItem.objects.create(order=order, product_name="B", unit_price="5.00",
                                 quantity=1)
        self.assertEqual(order.recalculate_total(), Decimal("55.00"))
        self.assertEqual(str(order), f"Order {order.number}")
        order.status = Order.Status.DELIVERED
        self.assertEqual(order.status_badge, "success")


class CancellationStockTests(TestCase):
    def setUp(self):
        self.product = make_product("Lamp", price="699.00", stock=3)
        self.order = Order.objects.create(user=make_user(), **SHIPPING)
        OrderItem.objects.create(order=self.order, product=self.product,
                                 product_name="Lamp", unit_price="699.00", quantity=2)

    def set_status(self, status):
        self.order.status = status
        self.order.save()

    def assertStock(self, expected):
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, expected)

    def test_cancel_restores_stock_once(self):
        self.set_status("cancelled")
        self.set_status("cancelled")
        self.assertStock(5)

    def test_other_status_changes_leave_stock_alone(self):
        self.set_status("paid")
        self.set_status("shipped")
        self.assertStock(3)

    def test_reopening_takes_stock_again(self):
        self.set_status("cancelled")
        self.set_status("pending")
        self.assertStock(3)

    def test_cancel_with_deleted_product(self):
        self.product.delete()
        self.set_status("cancelled")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "cancelled")

    def change_in_admin_list(self, status):
        return self.client.post(reverse("admin:orders_order_changelist"), {
            "form-TOTAL_FORMS": 1, "form-INITIAL_FORMS": 1,
            "form-0-id": self.order.pk, "form-0-status": status, "_save": "Save",
        })

    def test_admin_list_cancels_and_blocks_reopening_without_stock(self):
        self.client.force_login(make_user(is_staff=True, is_superuser=True))
        self.assertEqual(self.change_in_admin_list("cancelled").status_code, 302)
        self.assertStock(5)
        Product.objects.filter(pk=self.product.pk).update(stock=1)
        r = self.change_in_admin_list("pending")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "not enough")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "cancelled")
        self.assertStock(1)


class OrderNumberTests(TestCase):
    def new_order(self):
        return Order.objects.create(user=self.user, **SHIPPING)

    def setUp(self):
        self.user = make_user()

    def test_format_and_uniqueness(self):
        numbers = {self.new_order().number for _ in range(50)}
        self.assertEqual(len(numbers), 50)
        for number in numbers:
            self.assertRegex(number, r"^CM-\d{8}-[2-9A-HJ-NP-Z]{6}$")

    def test_number_is_kept_on_later_saves(self):
        order = self.new_order()
        number = order.number
        order.status = Order.Status.PAID
        order.save()
        order.refresh_from_db()
        self.assertEqual(order.number, number)

    def test_collision_picks_another_number(self):
        taken = self.new_order().number
        with mock.patch("orders.models.generate_order_number",
                        side_effect=[taken, "CM-20261229-AAAAAA"]):
            self.assertEqual(self.new_order().number, "CM-20261229-AAAAAA")

    def test_database_refuses_duplicates(self):
        order = self.new_order()
        with self.assertRaises(IntegrityError):
            Order.objects.create(user=self.user, number=order.number, **SHIPPING)


class OwnListingCheckoutTests(TestCase):
    def test_item_added_before_login_is_refused_at_checkout(self):
        seller = make_user("meera")
        mine = make_product("My Lamp", seller=seller, status="approved", stock=2)
        self.client.post(reverse("cart:add", args=[mine.pk]))  # logged out
        self.client.force_login(seller)
        self.assertEqual(self.client.session["cart"], {str(mine.pk): 1})
        r = self.client.post(reverse("orders:checkout"), SHIPPING, follow=True)
        self.assertRedirects(r, reverse("cart:detail"))
        self.assertContains(r, "buy your own listing. Remove “My Lamp”")
        self.assertFalse(Order.objects.exists())
        mine.refresh_from_db()
        self.assertEqual(mine.stock, 2)
