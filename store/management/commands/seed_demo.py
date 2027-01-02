"""Fill the catalog with demo categories and products.

    python manage.py seed_demo            # official store items + demo sellers
    python manage.py seed_demo --no-students

Images are drawn with Pillow, so no downloads are needed. Safe to re-run:
existing categories/products (matched by name) are left alone.
"""

import random
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from PIL import Image, ImageDraw, ImageFont

from store.models import Category, Product

CATALOG = {
    "Textbooks": [
        ("Engineering Mathematics Vol. 1", 450, "Covers calculus, ODEs and linear algebra."),
        ("Data Structures Using C", 380, "Classic DS textbook with solved examples."),
        ("Organic Chemistry Made Simple", 520, "Reaction mechanisms with diagrams."),
        ("Principles of Economics", 610, "Micro and macro fundamentals."),
    ],
    "Electronics": [
        ("Scientific Calculator fx-991", 1150, "Exam-approved, 417 functions."),
        ("Wireless Earbuds", 1499, "Bluetooth 5.3, 24h battery with case."),
        ("USB-C Power Bank 10000mAh", 999, "Fast charging for phones and tablets."),
        ("Arduino Uno Starter Kit", 1899, "Board, breadboard, sensors and jumpers."),
    ],
    "Dorm Essentials": [
        ("LED Study Lamp", 699, "Three brightness levels, USB powered."),
        ("Electric Kettle 1L", 849, "Auto shut-off, stainless steel."),
        ("Foldable Laundry Basket", 299, "Collapsible, fits under the bed."),
        ("Memory Foam Pillow", 899, "Washable cover, medium firmness."),
    ],
    "Stationery": [
        ("A4 Spiral Notebooks (Pack of 5)", 250, "200 ruled pages each."),
        ("Engineering Drawing Kit", 540, "Mini drafter, compass and scales."),
        ("Gel Pen Set (10 colours)", 120, "Smooth 0.5mm tips."),
    ],
    "Sports & Fitness": [
        ("Badminton Racket Pair", 1199, "Lightweight aluminium frame."),
        ("Yoga Mat 6mm", 599, "Anti-slip, with carry strap."),
        ("Football Size 5", 749, "Machine stitched, all-weather."),
    ],
    "Clothing": [
        ("College Hoodie", 1099, "Fleece-lined, unisex fit."),
        ("Lab Coat", 450, "Cotton, full sleeves, all sizes."),
    ],
}

SELLER_NAMES = {"demo_seller": ("Asha", "Rao"), "demo_seller2": ("Kiran", "Patel")}

STUDENT_LISTINGS = [
    # (username: internal, buyers see the name from SELLER_NAMES; product, category, price, status, description)
    ("demo_seller", "Used Physics Textbook (HC Verma)", "Textbooks", 300, "approved",
     "Both volumes, light pencil marks."),
    ("demo_seller", "Second-hand Study Table", "Dorm Essentials", 1200, "approved",
     "Sturdy wooden table, pick up from hostel block B."),
    ("demo_seller", "Graphing Calculator", "Electronics", 2500, "pending",
     "Works perfectly, includes batteries."),
    ("demo_seller2", "Cycle (Gearless)", "Sports & Fitness", 2800, "approved",
     "Two years old, new tyres."),
    ("demo_seller2", "Mini Fridge", "Dorm Essentials", 4500, "rejected",
     "50L mini fridge."),
]

PALETTE = [
    ((37, 99, 235), (59, 130, 246)),
    ((5, 150, 105), (16, 185, 129)),
    ((217, 119, 6), (245, 158, 11)),
    ((190, 18, 60), (244, 63, 94)),
    ((109, 40, 217), (139, 92, 246)),
    ((8, 145, 178), (6, 182, 212)),
]


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def draw_product_image(name, category, index=0):
    """Draw a simple 1000x1000 product placeholder: gradient, shape, label."""
    top, bottom = PALETTE[index % len(PALETTE)]
    img = Image.new("RGB", (1000, 1000), top)
    draw = ImageDraw.Draw(img)
    for y in range(1000):
        t = y / 999
        colour = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        draw.line([(0, y), (1000, y)], fill=colour)
    # Decorative shape per category.
    shape = sum(map(ord, category)) % 3
    box = (333, 217, 667, 550)
    if shape == 0:
        draw.rounded_rectangle(box, radius=40, fill=(255, 255, 255))
    elif shape == 1:
        draw.ellipse(box, fill=(255, 255, 255))
    else:
        draw.polygon([(500, 217), (667, 550), (333, 550)], fill=(255, 255, 255))
    words_alnum = [w for w in (
        "".join(ch for ch in w if ch.isalnum()) for w in name.split()) if w]
    initials = "".join(w[0] for w in words_alnum[:2]).upper() or "CM"
    font_big = _font(120)
    draw.text((500, 383), initials, font=font_big, fill=top, anchor="mm")
    # Wrapped product name.
    font = _font(56)
    words, lines, line = name.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > 866 and line:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    y = 667
    for text in lines[:3]:
        draw.text((500, y), text, font=font, fill=(255, 255, 255), anchor="mm")
        y += 73
    draw.text((500, 933), category.upper(), font=_font(36),
              fill=(255, 255, 255), anchor="mm")
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return ContentFile(buf.getvalue(), name="seed.jpg")


class Command(BaseCommand):
    help = "Seed demo categories and products (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--no-students", action="store_true",
                            help="Only create official CampusMart Store products")
        parser.add_argument("--no-images", action="store_true",
                            help="Skip drawing product images (faster)")

    @transaction.atomic
    def handle(self, *args, **opts):
        rng = random.Random(42)
        created_cats = created_products = 0
        categories = {}
        for name in CATALOG:
            cat, made = Category.get_or_create_by_name(name)
            categories[name] = cat
            created_cats += made

        index = 0
        for cat_name, items in CATALOG.items():
            for name, price, desc in items:
                index += 1
                if Product.objects.filter(name=name, seller__isnull=True).exists():
                    continue
                product = Product(
                    category=categories[cat_name],
                    name=name,
                    description=desc,
                    condition=Product.Condition.NEW,
                    price=Decimal(price),
                    stock=rng.randint(0, 40) if index % 7 else 0,
                    is_featured=index % 3 == 0,
                )
                if not opts["no_images"]:
                    product.image = draw_product_image(name, cat_name, index)
                product.save()
                created_products += 1

        if not opts["no_students"]:
            User = get_user_model()
            for username, name, cat_name, price, status, desc in STUDENT_LISTINGS:
                index += 1
                seller, made = User.objects.get_or_create(
                    username=username,
                    defaults={"email": f"{username}@college.edu"},
                )
                if not seller.first_name:
                    seller.first_name, seller.last_name = SELLER_NAMES[username]
                    seller.save(update_fields=["first_name", "last_name"])
                if made:
                    seller.set_unusable_password()
                    seller.save()
                if Product.objects.filter(name=name, seller=seller).exists():
                    continue
                cat = categories.get(cat_name) or Category.get_or_create_by_name(
                    cat_name)[0]
                product = Product(
                    category=cat, seller=seller, name=name, description=desc,
                    location="Main Campus", condition=Product.Condition.GOOD,
                    price=Decimal(price), stock=1, status=status,
                    rejected_reason=(
                        "Electrical appliances over 40L are not allowed in hostels."
                        if status == "rejected" else ""
                    ),
                )
                if not opts["no_images"]:
                    product.image = draw_product_image(name, cat_name, index)
                product.save()
                created_products += 1

        self.stdout.write(self.style.SUCCESS(
            f"Seed complete: {created_cats} new categories, "
            f"{created_products} new products."
        ))
