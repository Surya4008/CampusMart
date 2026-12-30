from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("orders", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="order",
            name="number",
            field=models.CharField(editable=False, max_length=20, null=True,
                                   verbose_name="order number"),
        ),
    ]
