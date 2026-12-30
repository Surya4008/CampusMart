from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("orders", "0003_backfill_order_numbers")]

    operations = [
        migrations.AlterField(
            model_name="order",
            name="number",
            field=models.CharField(editable=False, max_length=20, unique=True,
                                   verbose_name="order number"),
        ),
    ]
