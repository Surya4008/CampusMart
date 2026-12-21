from django.test import TestCase
from django.urls import resolve, reverse
from PIL import Image

from orders.models import Order, OrderItem
from store.models import Category, Product

from .factories import image_file, make_category, make_product, make_user


def listing_data(category=None, **extra):
    data = {
        "category": category.pk if category else "",
        "new_category": "",
        "name": "Used Drafter",
        "description": "Barely used",
        "price": "350.00",
        "stock": "1",
    }
    data.update(extra)
    return data


class SellerAccessTests(TestCase):
    def test_dashboard_requires_login(self):
        r = self.client.get(reverse("seller:dashboard"))
        self.assertRedirects(r, "/auth/login/?next=/seller/")

    def test_create_requires_login(self):
        r = self.client.get(reverse("seller:product_create"))
        self.assertEqual(r.status_code, 302)

    def test_fixed_routes_precede_username_route(self):
        self.assertEqual(resolve("/seller/").url_name, "dashboard")
        self.assertEqual(resolve("/seller/orders/").url_name, "orders")
        self.assertEqual(resolve("/seller/products/new/").url_name, "product_create")
        self.assertEqual(resolve("/seller/someone/").url_name, "profile")

    def test_user_named_orders_does_not_hijack_route(self):
        make_user("orders")
        self.client.force_login(make_user())
        r = self.client.get("/seller/orders/")
        self.assertTemplateUsed(r, "seller/orders.html")


class SellerDashboardTests(TestCase):
    def setUp(self):
        self.seller = make_user()
        self.client.force_login(self.seller)

    def test_shows_only_own_listings_and_stats(self):
        make_product("Mine Live", seller=self.seller, status="approved")
        make_product("Mine Pending", seller=self.seller)
        make_product("Mine Rejected", seller=self.seller, status="rejected",
                     rejected_reason="No photo")
        make_product("Not Mine", seller=make_user())
        r = self.client.get(reverse("seller:dashboard"))
        self.assertContains(r, "Mine Live")
        self.assertNotContains(r, "Not Mine")
        self.assertContains(r, "No photo")
        self.assertEqual(r.context["stats"],
                         {"total": 3, "approved": 1, "pending": 1, "rejected": 1})


class ListingCreateTests(TestCase):
    def setUp(self):
        self.seller = make_user()
        self.client.force_login(self.seller)
        self.cat = make_category("Stationery")

    def test_create_listing_starts_pending(self):
        r = self.client.post(reverse("seller:product_create"), listing_data(self.cat))
        self.assertRedirects(r, reverse("seller:dashboard"))
        p = Product.objects.get(name="Used Drafter")
        self.assertEqual(p.seller, self.seller)
        self.assertEqual(p.status, Product.Status.PENDING)
        self.assertFalse(Product.objects.public().filter(pk=p.pk).exists())

    def test_status_cannot_be_injected(self):
        self.client.post(reverse("seller:product_create"),
                         listing_data(self.cat, status="approved", is_featured="on"))
        p = Product.objects.get(name="Used Drafter")
        self.assertEqual(p.status, Product.Status.PENDING)
        self.assertFalse(p.is_featured)

    def test_category_required(self):
        r = self.client.post(reverse("seller:product_create"), listing_data())
        self.assertEqual(r.status_code, 200)
        self.assertFormError(r.context["form"], "category",
                             "Choose a category or create a new one.")

    def test_new_category_created_and_visible(self):
        self.client.post(reverse("seller:product_create"),
                         listing_data(new_category="Lab Coats"))
        cat = Category.objects.get(slug="lab-coats")
        self.assertEqual(Product.objects.get(name="Used Drafter").category, cat)
        self.assertContains(self.client.get("/"), "Lab Coats")

    def test_new_category_dedupes_case_insensitively(self):
        make_category("Lab Coats")
        self.client.post(reverse("seller:product_create"),
                         listing_data(new_category="lab coats"))
        self.assertEqual(Category.objects.filter(slug="lab-coats").count(), 1)

    def test_new_category_wins_over_dropdown(self):
        self.client.post(reverse("seller:product_create"),
                         listing_data(self.cat, new_category="Musical Instruments"))
        p = Product.objects.get(name="Used Drafter")
        self.assertEqual(p.category.name, "Musical Instruments")

    def test_uploaded_image_resized(self):
        data = listing_data(self.cat)
        data["image"] = image_file(size=(1000, 400))
        self.client.post(reverse("seller:product_create"), data)
        p = Product.objects.get(name="Used Drafter")
        with Image.open(p.image.path) as img:
            self.assertEqual(img.size, (600, 600))

    def test_invalid_price_rejected(self):
        r = self.client.post(reverse("seller:product_create"),
                             listing_data(self.cat, price="-5"))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Product.objects.exists())


class ListingOwnershipTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.other = make_user()
        self.product = make_product("Owner Item", seller=self.owner, status="approved")
        self.official = make_product("Official Item")

    def test_edit_own_resubmits_for_approval(self):
        self.client.force_login(self.owner)
        url = reverse("seller:product_edit", args=[self.product.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, listing_data(self.product.category, name="Owner Item v2"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Owner Item v2")
        self.assertEqual(self.product.status, Product.Status.PENDING)

    def test_edit_someone_elses_is_404(self):
        self.client.force_login(self.other)
        url = reverse("seller:product_edit", args=[self.product.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(url, listing_data(self.product.category)).status_code, 404
        )

    def test_edit_official_is_404(self):
        self.client.force_login(self.owner)
        url = reverse("seller:product_edit", args=[self.official.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_delete_someone_elses_is_404(self):
        self.client.force_login(self.other)
        url = reverse("seller:product_delete", args=[self.product.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())

    def test_delete_own_confirms_then_deletes(self):
        self.client.force_login(self.owner)
        url = reverse("seller:product_delete", args=[self.product.pk])
        self.assertContains(self.client.get(url), "Yes, delete")
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())
        self.assertRedirects(self.client.post(url), reverse("seller:dashboard"))
        self.assertFalse(Product.objects.filter(pk=self.product.pk).exists())


class SellerOrdersTabTests(TestCase):
    def test_shows_only_sellers_items_with_buyer_and_totals(self):
        seller, rival, buyer = make_user(), make_user(), make_user("buyer1")
        mine = make_product("My Book", seller=seller, status="approved", price="200")
        theirs = make_product("Their Book", seller=rival, status="approved")
        order = Order.objects.create(
            user=buyer, full_name="Asha Buyer", email="a@x.in", address="Hostel 1",
            city="Chennai", postal_code="600001", phone="9876543210", total=500,
        )
        OrderItem.objects.create(order=order, product=mine, seller=seller,
                                 product_name="My Book", unit_price=200, quantity=2)
        OrderItem.objects.create(order=order, product=theirs, seller=rival,
                                 product_name="Their Book", unit_price=100, quantity=1)
        self.client.force_login(seller)
        r = self.client.get(reverse("seller:orders"))
        self.assertContains(r, "My Book")
        self.assertContains(r, "Asha Buyer")
        self.assertContains(r, "₹400.00")
        self.assertNotContains(r, "Their Book")

    def test_sales_survive_listing_deletion(self):
        seller, buyer = make_user(), make_user()
        p = make_product("Temp", seller=seller, status="approved")
        order = Order.objects.create(user=buyer, full_name="B", email="b@x.in",
                                     address="a", city="c", postal_code="1234",
                                     phone="9999999")
        OrderItem.objects.create(order=order, product=p, seller=seller,
                                 product_name="Temp", unit_price=10, quantity=1)
        p.delete()
        self.client.force_login(seller)
        self.assertContains(self.client.get(reverse("seller:orders")), "Temp")
