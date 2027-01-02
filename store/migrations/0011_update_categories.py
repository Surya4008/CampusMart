"""Renames, removals and new categories. Safe to run again, and a category that
doesn't exist is skipped."""

from django.db import migrations
from django.db.models import Q

RENAMED = [
    # old slug, new name, new slug
    ("sports-fitness", "Sports", "sports"),
    ("textbooks", "Books", "books"),
]

NEW = [
    ("Beauty", "beauty", "Only list beauty products that are new or sealed."),
    ("Health & Wellness", "health-wellness",
     "Medicines are not allowed: no tablets, syrups, injections, prescription or "
     "over-the-counter drugs, or supplements sold as medicine. Thermometers, "
     "first-aid kits, BP monitors, hot-water bags, supports and braces are fine."),
    ("Mobiles", "mobiles", ""),
    ("Furniture", "furniture", ""),
]

ICONS = [
    "clothing", "dorm-essentials", "electronics", "sports", "stationery", "books",
    "beauty", "health-wellness", "mobiles", "furniture",
]


def find(Category, name, slug):
    return Category.objects.filter(Q(slug=slug) | Q(name__iexact=name))


def retire(Product, old, target):
    """Move the products of `old` to `target` and hide `old`."""
    moving = Product.objects.filter(category=old)
    names = list(moving.values_list("name", flat=True))
    moving.update(category=target)
    old.is_active = False
    old.save()
    for name in names:
        print(f"  Moved from {old.name} to {target.name}: {name}")


def forwards(apps, schema_editor):
    Category = apps.get_model("store", "Category")
    Product = apps.get_model("store", "Product")

    for old_slug, name, slug in RENAMED:
        old = Category.objects.filter(slug=old_slug).first()
        if old is None:
            continue
        existing = find(Category, name, slug).exclude(pk=old.pk).first()
        if existing:  # someone already made the new one by hand
            retire(Product, old, existing)
        else:
            old.name, old.slug = name, slug
            old.save()

    hospitality = Category.objects.filter(slug="hospitality").first()
    dorm = Category.objects.filter(slug="dorm-essentials").first()
    if hospitality and dorm:
        retire(Product, hospitality, dorm)

    for name, slug, rule in NEW:
        category = find(Category, name, slug).first()
        if category is None:
            Category.objects.create(name=name, slug=slug, selling_rule=rule)
        elif rule and not category.selling_rule:
            category.selling_rule = rule
            category.save()

    for icon in ICONS:
        Category.objects.filter(slug=icon, icon="").update(icon=icon)


class Migration(migrations.Migration):

    dependencies = [("store", "0010_category_icon_rule_report")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
