from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from PIL import Image

from store.management.commands.seed_demo import CATALOG, STUDENT_LISTINGS
from store.models import Category, Product


def seed(*args):
    out = StringIO()
    call_command("seed_demo", *args, stdout=out)
    return out.getvalue()


class SeedCommandTests(TestCase):
    def test_creates_categories_and_products(self):
        seed("--no-images")
        # The migrations already made the four without demo products.
        main = Category.objects.filter(parent=None)
        self.assertEqual(main.count(), len(CATALOG) + 4)
        self.assertFalse(main.filter(icon="").exists())
        official = sum(len(v) for v in CATALOG.values())
        self.assertEqual(Product.objects.official().count(), official)
        self.assertEqual(Product.objects.student_listings().count(),
                         len(STUDENT_LISTINGS))

    def test_idempotent(self):
        seed("--no-images")
        before = Product.objects.count()
        out = seed("--no-images")
        self.assertEqual(Product.objects.count(), before)
        self.assertIn("0 new products", out)

    def test_no_students_flag(self):
        seed("--no-images", "--no-students")
        self.assertFalse(Product.objects.student_listings().exists())

    def test_student_listing_statuses(self):
        seed("--no-images")
        statuses = set(Product.objects.student_listings().values_list("status",
                                                                       flat=True))
        self.assertEqual(statuses, {"approved", "pending", "rejected"})
        rejected = Product.objects.get(status="rejected")
        self.assertTrue(rejected.rejected_reason)

    def test_pillow_images_are_1000_square(self):
        seed("--no-students")
        p = Product.objects.exclude(image="").first()
        self.assertIsNotNone(p)
        with Image.open(p.image.path) as img:
            self.assertEqual(img.size, (1000, 1000))

    def test_featured_and_out_of_stock_present(self):
        seed("--no-images", "--no-students")
        self.assertTrue(Product.objects.filter(is_featured=True).exists())
        self.assertTrue(Product.objects.filter(stock=0).exists())
