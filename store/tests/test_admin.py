from django.contrib.admin.sites import site
from django.test import TestCase
from django.urls import reverse

from orders.admin import OrderAdmin
from orders.models import Order, OrderItem
from store.admin import ProductAdmin
from store.models import Category, Product

from .factories import make_admin, make_category, make_product, make_user


class AdminTestCase(TestCase):
    def setUp(self):
        self.admin_user = make_admin()
        self.client.force_login(self.admin_user)

    def run_action(self, action, products):
        return self.client.post(
            reverse("admin:store_product_changelist"),
            {"action": action, "_selected_action": [p.pk for p in products]},
            follow=True,
        )


class ProductAdminTests(AdminTestCase):
    def test_changelist_and_change_form_load(self):
        p = make_product("Kettle", seller=make_user("sam"))
        r = self.client.get(reverse("admin:store_product_changelist"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Kettle")
        self.assertContains(r, "sam")
        r = self.client.get(reverse("admin:store_product_change", args=[p.pk]))
        self.assertEqual(r.status_code, 200)

    def test_list_editable_configuration(self):
        admin = site._registry[Product]
        self.assertIsInstance(admin, ProductAdmin)
        self.assertEqual(set(admin.list_editable),
                         {"price", "stock", "available", "is_featured"})

    def test_approve_action(self):
        p = make_product(seller=make_user(), status="rejected", rejected_reason="x")
        self.run_action("approve_listings", [p])
        p.refresh_from_db()
        self.assertEqual(p.status, Product.Status.APPROVED)
        self.assertEqual(p.rejected_reason, "")
        self.assertTrue(Product.objects.public().filter(pk=p.pk).exists())

    def test_reject_action_sets_default_reason(self):
        p = make_product(seller=make_user())
        self.run_action("reject_listings", [p])
        p.refresh_from_db()
        self.assertEqual(p.status, Product.Status.REJECTED)
        self.assertIn("guidelines", p.rejected_reason)

    def test_reject_action_keeps_specific_reason(self):
        p = make_product(seller=make_user(), rejected_reason="Counterfeit item")
        self.run_action("reject_listings", [p])
        p.refresh_from_db()
        self.assertEqual(p.rejected_reason, "Counterfeit item")

    def test_feature_actions(self):
        p = make_product()
        self.run_action("make_featured", [p])
        p.refresh_from_db()
        self.assertTrue(p.is_featured)
        self.run_action("make_unfeatured", [p])
        p.refresh_from_db()
        self.assertFalse(p.is_featured)

    def test_availability_actions(self):
        p = make_product()
        self.run_action("make_unavailable", [p])
        p.refresh_from_db()
        self.assertFalse(p.available)
        self.run_action("make_available", [p])
        p.refresh_from_db()
        self.assertTrue(p.available)

    def test_display_helpers(self):
        admin = site._registry[Product]
        official = make_product(stock=0)
        listing = make_product(seller=make_user("lee"), stock=3)
        self.assertEqual(admin.seller_display(official), "CampusMart Store")
        self.assertEqual(admin.seller_display(listing), "lee@college.edu")
        self.assertIn("Out of stock", admin.stock_badge(official))
        self.assertIn("Low", admin.stock_badge(listing))
        self.assertEqual(admin.thumbnail(official), "—")

    def test_stock_and_owner_filters(self):
        make_product("Empty", stock=0)
        make_product("Plenty", stock=50, seller=make_user())
        url = reverse("admin:store_product_changelist")
        r = self.client.get(url, {"stock_status": "out"})
        self.assertContains(r, "Empty")
        self.assertNotContains(r, "Plenty")
        r = self.client.get(url, {"owner": "student"})
        self.assertContains(r, "Plenty")
        self.assertNotContains(r, "Empty")

    def test_non_staff_cannot_access_admin(self):
        self.client.force_login(make_user())
        r = self.client.get(reverse("admin:store_product_changelist"))
        self.assertEqual(r.status_code, 302)


class CategoryAdminTests(AdminTestCase):
    def test_product_count_column(self):
        cat = make_category("Books")
        make_product(category=cat)
        make_product(category=cat)
        r = self.client.get(reverse("admin:store_category_changelist"))
        self.assertContains(r, "Books")
        admin = site._registry[Category]
        obj = admin.get_queryset(None).get(pk=cat.pk)
        self.assertEqual(admin.product_count(obj), 2)
        self.assertEqual(admin.prepopulated_fields, {"slug": ("name",)})


class OrderAdminTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.order = Order.objects.create(
            user=make_user(), full_name="Buyer", email="b@x.in", address="a",
            city="c", postal_code="1234", phone="9999999", total=100,
        )
        OrderItem.objects.create(order=self.order, product_name="Snapshot Pen",
                                 unit_price=50, quantity=2)

    def test_changelist_filter_and_detail(self):
        url = reverse("admin:orders_order_changelist")
        self.assertEqual(self.client.get(url, {"status__exact": "pending"}).status_code,
                         200)
        r = self.client.get(reverse("admin:orders_order_change", args=[self.order.pk]))
        self.assertContains(r, "Snapshot Pen")

    def test_configuration(self):
        admin = site._registry[Order]
        self.assertIsInstance(admin, OrderAdmin)
        self.assertEqual(admin.list_editable, ["status"])
        self.assertEqual(admin.date_hierarchy, "created")
        inline = admin.inlines[0](Order, site)
        self.assertFalse(inline.has_add_permission(None))
        self.assertIn("product_name", inline.readonly_fields)

    def test_change_status_from_list(self):
        url = reverse("admin:orders_order_changelist")
        data = {
            "form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1",
            "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "1000",
            "form-0-id": str(self.order.pk), "form-0-status": "shipped",
            "_save": "Save",
        }
        self.client.post(url, data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.SHIPPED)


class UserAdminTests(AdminTestCase):
    def test_user_list_and_password_reset_form(self):
        student = make_user("rahul")
        r = self.client.get(reverse("admin:auth_user_changelist"))
        self.assertContains(r, "rahul")
        url = reverse("admin:auth_user_password_change", args=[student.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {"password1": "Brand-New-Pass-42",
                                   "password2": "Brand-New-Pass-42",
                                   "usable_password": "true"})
        self.assertEqual(r.status_code, 302)
        student.refresh_from_db()
        self.assertTrue(student.check_password("Brand-New-Pass-42"))
