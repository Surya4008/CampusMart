from django.test import TestCase
from django.urls import resolve, reverse
from django.utils import timezone
from PIL import Image

from orders.models import Order, OrderItem
from store.models import Category, Product

from .factories import image_file, make_category, make_product, make_user


def listing_data(category=None, **extra):
    data = {
        "category": category.pk if category else "",
        "name": "Used Drafter",
        "description": "Barely used",
        "location": "Hostel B",
        "condition": "good",
        "actual_price": "500.00",
        "price": "350.00",
        "stock": "1",
        "photos": image_file(),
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
        self.assertEqual(resolve("/seller/u/7/").url_name, "profile")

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
                             "This field is required.")

    def test_description_location_and_condition_required(self):
        for field in ("description", "location", "condition"):
            for blank in ("", "   "):
                r = self.client.post(reverse("seller:product_create"),
                                     listing_data(self.cat, **{field: blank}))
                self.assertIn(field, r.context["form"].errors)
        self.assertFalse(Product.objects.exists())

    def test_invalid_condition_rejected(self):
        r = self.client.post(reverse("seller:product_create"),
                             listing_data(self.cat, condition="mint"))
        self.assertIn("condition", r.context["form"].errors)

    def test_condition_and_location_saved_and_shown(self):
        self.client.post(reverse("seller:product_create"),
                         listing_data(self.cat, condition="like_new"))
        p = Product.objects.get(name="Used Drafter")
        self.assertEqual(p.condition, Product.Condition.LIKE_NEW)
        r = self.client.get(p.get_absolute_url())
        self.assertContains(r, "Hostel B")
        self.assertContains(r, "Like new</span>")
        r = self.client.get(reverse("seller:product_edit", args=[p.pk]))
        self.assertContains(r, '<option value="like_new" selected>')

    def test_posting_date_is_automatic(self):
        r = self.client.get(reverse("seller:product_create"))
        self.assertNotContains(r, "posted_on")
        old = "2020-01-05"
        self.client.post(reverse("seller:product_create"),
                         listing_data(self.cat, posted_on=old, created=old))
        p = Product.objects.get(name="Used Drafter")
        self.assertEqual(timezone.localdate(p.created), timezone.localdate())
        created = p.created
        self.client.post(reverse("seller:product_edit", args=[p.pk]),
                         listing_data(self.cat, posted_on=old, created=old))
        p.refresh_from_db()
        self.assertEqual(p.created, created)

    def test_students_cannot_create_categories(self):
        url = reverse("seller:product_create")
        self.assertNotContains(self.client.get(url), "new_category")
        r = self.client.post(url, listing_data(new_category="Lab Coats"))
        self.assertIn("category", r.context["form"].errors)
        self.client.post(url, listing_data(self.cat, new_category="Lab Coats"))
        self.assertEqual(Product.objects.get().category, self.cat)
        self.assertFalse(Category.objects.filter(name__iexact="lab coats").exists())

    def test_inactive_category_only_kept_by_its_own_listing(self):
        old = Category.objects.create(name="Old", is_active=False)
        r = self.client.post(reverse("seller:product_create"), listing_data(old))
        self.assertIn("category", r.context["form"].errors)
        mine = make_product("Mine", category=old, seller=self.seller)
        r = self.client.post(reverse("seller:product_edit", args=[mine.pk]),
                             listing_data(old))
        self.assertRedirects(r, reverse("seller:dashboard"))

    def test_uploaded_image_resized(self):
        data = listing_data(self.cat, photos=image_file(size=(1000, 400)))
        self.client.post(reverse("seller:product_create"), data)
        p = Product.objects.get(name="Used Drafter")
        with Image.open(p.image.path) as img:
            self.assertEqual(img.size, (1000, 1000))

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
        self.assertContains(r, "₹400<")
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
