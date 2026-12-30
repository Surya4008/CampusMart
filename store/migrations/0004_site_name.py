from django.db import migrations


def set_site_name(apps, schema_editor):
    """Replace Django's default "example.com" name, which allauth shows."""
    Site = apps.get_model("sites", "Site")
    site, _ = Site.objects.get_or_create(
        pk=1, defaults={"domain": "example.com", "name": "CampusMart"}
    )
    if site.name == "example.com":
        site.name = "CampusMart"
        site.save(update_fields=["name"])


class Migration(migrations.Migration):

    dependencies = [
        ("store", "0003_remove_product_rating"),
        ("sites", "0002_alter_domain_unique"),
    ]

    operations = [
        migrations.RunPython(set_site_name, migrations.RunPython.noop),
    ]
