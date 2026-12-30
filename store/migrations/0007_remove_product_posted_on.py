from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [("store", "0006_backfill_condition_and_created")]

    operations = [migrations.RemoveField(model_name="product", name="posted_on")]
