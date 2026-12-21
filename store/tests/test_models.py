from decimal import Decimal

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from PIL import Image

from store.models import Category, Product

from .factories import image_file, make_category, make_product, make_user


class CategoryModelTests(TestCase):
    def test_slug_generated_from_name(self):
        self.assertEqual(Category.objects.create(name="Dorm Essentials").slug,
                         "dorm-essentials")

    def test_name_is_unique(self):
        Category.objects.create(name="Books")
        with self.assertRaises(IntegrityError):
            Category.objects.create(name="Books", slug="books-2")

    def test_get_or_create_by_name_creates(self):
        cat, created = Category.get_or_create_by_name("Lab Coats")
        self.assertTrue(created)
        self.assertEqual(cat.slug, "lab-coats")

    def test_get_or_create_by_name_is_case_insensitive(self):
        first, _ = Category.get_or_create_by_name("Lab Coats")
        again, created = Category.get_or_create_by_name("lab COATS")
        self.assertFalse(created)
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(Category.objects.count(), 1)

    def test_get_or_create_by_name_collapses_whitespace(self):
        cat, _ = Category.get_or_create_by_name("  Lab    Coats ")
        self.assertEqual(cat.name, "Lab Coats")

    def test_absolute_url(self):
        self.assertEqual(make_category("Books").get_absolute_url(), "/category/books/")


class ProductModelTests(TestCase):
    def test_slug_generated_and_unique(self):
        cat = make_category()
        a = make_product("Calculator", category=cat)
        b = make_product("Calculator", category=cat)
        self.assertEqual(a.slug, "calculator")
        self.assertEqual(b.slug, "calculator-2")

    def test_official_product_auto_approved(self):
        self.assertEqual(make_product().status, Product.Status.APPROVED)
        self.assertTrue(make_product().is_official)

    def test_student_listing_starts_pending(self):
        p = make_product(seller=make_user())
        self.assertEqual(p.status, Product.Status.PENDING)
        self.assertFalse(p.is_official)

    def test_approving_clears_rejected_reason(self):
        p = make_product(seller=make_user(), status="rejected",
                         rejected_reason="Blurry photo")
        p.status = Product.Status.APPROVED
        p.save()
        self.assertEqual(p.rejected_reason, "")

    def test_public_queryset_filters_status_and_availability(self):
        seller = make_user()
        live = make_product(seller=seller, status="approved")
        make_product(seller=seller, status="pending")
        make_product(seller=seller, status="rejected")
        make_product(available=False)
        self.assertEqual(list(Product.objects.public()), [live])

    def test_official_and_student_querysets(self):
        official = make_product()
        listing = make_product(seller=make_user())
        self.assertEqual(list(Product.objects.official()), [official])
        self.assertEqual(list(Product.objects.student_listings()), [listing])

    def test_seller_delete_keeps_product_as_null_seller(self):
        seller = make_user()
        p = make_product(seller=seller, status="approved")
        seller.delete()
        p.refresh_from_db()
        self.assertIsNone(p.seller)

    def test_stock_status(self):
        self.assertEqual(make_product(stock=0).stock_status, "out")
        self.assertEqual(make_product(stock=3).stock_status, "low")
        self.assertEqual(make_product(stock=50).stock_status, "ok")

    def test_star_list(self):
        p = make_product(rating=Decimal("3.5"))
        self.assertEqual(p.star_list, ["full", "full", "full", "half", "empty"])

    def test_price_must_be_positive(self):
        p = make_product()
        p.price = Decimal("0")
        with self.assertRaises(ValidationError):
            p.full_clean()

    def test_rating_max_five(self):
        p = make_product()
        p.rating = Decimal("5.5")
        with self.assertRaises(ValidationError):
            p.full_clean()

    def test_image_resized_to_600_square(self):
        p = make_product(image=image_file(size=(1200, 800)))
        with Image.open(p.image.path) as img:
            self.assertEqual(img.size, (600, 600))
            self.assertEqual(img.format, "JPEG")

    def test_rgba_image_converted(self):
        p = make_product(image=image_file(size=(300, 900), mode="RGBA"))
        with Image.open(p.image.path) as img:
            self.assertEqual(img.mode, "RGB")
            self.assertEqual(img.size, (600, 600))

    def test_image_not_reprocessed_on_plain_save(self):
        p = make_product(image=image_file())
        name = p.image.name
        p.stock = 3
        p.save()
        self.assertEqual(p.image.name, name)

    def test_visible_to(self):
        owner, other = make_user(), make_user()
        staff = make_user(is_staff=True)
        pending = make_product(seller=owner)
        self.assertTrue(pending.visible_to(owner))
        self.assertTrue(pending.visible_to(staff))
        self.assertFalse(pending.visible_to(other))
        self.assertFalse(pending.visible_to(AnonymousUser()))
        self.assertTrue(make_product().visible_to(AnonymousUser()))

    def test_str_and_url(self):
        p = make_product("Hoodie")
        self.assertEqual(str(p), "Hoodie")
        self.assertEqual(p.get_absolute_url(), "/product/hoodie/")
