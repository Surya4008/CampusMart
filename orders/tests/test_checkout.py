from decimal import Decimal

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
        self.assertContains(r, f"#{self.order.pk}")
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
        self.assertEqual(self.client.get(self.order.get_absolute_url()).status_code, 404)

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
        self.assertEqual(str(order), f"Order #{order.pk}")
        order.status = Order.Status.DELIVERED
        self.assertEqual(order.status_badge, "success")
