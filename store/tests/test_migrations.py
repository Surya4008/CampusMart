from datetime import date, datetime, timezone as tz

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class PhaseOneMigrationTests(TransactionTestCase):
    """Runs the real migrations over rows shaped like the old database."""

    before = [("store", "0004_site_name"), ("orders", "0001_initial")]
    after = [("store", "0007_remove_product_posted_on"),
             ("orders", "0004_order_number_unique")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return MigrationExecutor(connection).loader.project_state(targets).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_existing_products_and_orders_survive(self):
        user = get_user_model().objects.create_user("old")
        apps = self.migrate(self.before)
        Product, Order = apps.get_model("store", "Product"), apps.get_model("orders",
                                                                           "Order")
        cat = apps.get_model("store", "Category").objects.create(name="C", slug="c")
        made = datetime(2026, 12, 21, 10, 30, tzinfo=tz.utc)
        for slug, seller, posted in (("official", None, date(2026, 12, 21)),
                                     ("student", user.pk, date(2026, 11, 2))):
            Product.objects.create(name=slug, slug=slug, category=cat, price=5,
                                   seller_id=seller, posted_on=posted)
        Product.objects.update(created=made)
        for _ in range(3):
            Order.objects.create(user_id=user.pk, full_name="B", total=5)
        Order.objects.update(created=made)

        apps = self.migrate(self.after)
        Product = apps.get_model("store", "Product")
        official = Product.objects.get(slug="official")
        student = Product.objects.get(slug="student")
        self.assertEqual((official.condition, student.condition), ("new", "good"))
        self.assertEqual(official.created, made)
        moved = timezone.localtime(student.created)
        self.assertEqual(moved.date(), date(2026, 11, 2))
        self.assertEqual(moved.time(), timezone.localtime(made).time())
        self.assertTrue(apps.get_model("store", "Category").objects.get(slug="c").is_active)
        numbers = set(apps.get_model("orders", "Order").objects.values_list(
            "number", flat=True))
        self.assertEqual(len(numbers), 3)
        for number in numbers:
            self.assertRegex(number, r"^CM-20261221-[2-9A-HJ-NP-Z]{6}$")
