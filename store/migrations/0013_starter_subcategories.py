"""A few subcategories to start from. Safe to run again: names already in use
and missing parents are skipped."""

from django.db import migrations
from django.db.models import Q

STARTERS = {
    "electronics": ["Laptops", "Audio", "Accessories"],
    "books": ["Engineering", "Competitive exams", "Novels"],
    "sports": ["Cricket", "Football", "Badminton", "Gym"],
    "furniture": ["Tables", "Chairs", "Storage"],
}


def forwards(apps, schema_editor):
    Category = apps.get_model("store", "Category")
    for parent_slug, names in STARTERS.items():
        parent = Category.objects.filter(slug=parent_slug, parent=None).first()
        if parent is None:
            continue
        for name in names:
            slug = name.lower().replace(" ", "-")
            if not Category.objects.filter(Q(slug=slug) | Q(name__iexact=name)).exists():
                Category.objects.create(name=name, slug=slug, parent=parent)


class Migration(migrations.Migration):

    dependencies = [("store", "0012_prices_likes_subcategories")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
