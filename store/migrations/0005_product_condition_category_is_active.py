from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("store", "0004_site_name")]

    operations = [
        migrations.AddField(
            model_name="category",
            name="is_active",
            field=models.BooleanField(
                default=True,
                help_text="Untick to hide it from menus, filters and the sell form. "
                          "Its products stay in the shop.",
                verbose_name="active",
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="condition",
            field=models.CharField(
                choices=[("new", "Brand new"), ("like_new", "Like new"),
                         ("good", "Good"), ("fair", "Fair")],
                default="good",
                max_length=10,
            ),
            preserve_default=False,
        ),
    ]
