from django.db import migrations


def add_covers(apps, schema_editor):
    """Each existing photo becomes its product's first ProductImage.

    Only the file name is copied: the file and Product.image stay as they are.
    """
    Product = apps.get_model("store", "Product")
    ProductImage = apps.get_model("store", "ProductImage")
    covers = (
        Product.objects.exclude(image="").filter(photos__isnull=True)
        .values_list("pk", "image")
    )
    ProductImage.objects.bulk_create(
        [ProductImage(product_id=pk, image=name, order=0) for pk, name in covers],
        batch_size=500,
    )


class Migration(migrations.Migration):

    dependencies = [("store", "0008_product_image")]

    operations = [migrations.RunPython(add_covers, migrations.RunPython.noop)]
