from django.db import migrations
from django.utils import timezone


def forwards(apps, schema_editor):
    """Student listings start as "Good" (set by 0005); store items are new.

    A posting date chosen by the seller moves into `created`, keeping its time.
    """
    Product = apps.get_model("store", "Product")
    Product.objects.filter(seller__isnull=True).update(condition="new")
    for pk, created, posted_on in Product.objects.values_list(
        "pk", "created", "posted_on"
    ):
        local = timezone.localtime(created)
        if local.date() != posted_on:
            Product.objects.filter(pk=pk).update(created=local.replace(
                year=posted_on.year, month=posted_on.month, day=posted_on.day
            ))


def backwards(apps, schema_editor):
    Product = apps.get_model("store", "Product")
    for pk, created in Product.objects.values_list("pk", "created"):
        Product.objects.filter(pk=pk).update(posted_on=timezone.localdate(created))


class Migration(migrations.Migration):

    dependencies = [("store", "0005_product_condition_category_is_active")]

    operations = [migrations.RunPython(forwards, backwards)]
