"""Catalog models: categories and products (official + student listings)."""

from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils.text import slugify
from PIL import Image, ImageOps

IMAGE_SIZE = (600, 600)


def unique_slug(model, value, instance_pk=None, max_length=50):
    """Return a slug for `value` that is unique in `model` (adds -2, -3...)."""
    base = slugify(value)[: max_length - 6] or "item"
    slug = base
    n = 2
    qs = model.objects.all()
    if instance_pk:
        qs = qs.exclude(pk=instance_pk)
    while qs.filter(slug=slug).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug


def resize_to_square(file_obj, size=IMAGE_SIZE):
    """Resize any uploaded image to a 600x600 JPEG, padding with white."""
    with Image.open(file_obj) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
        img = ImageOps.pad(img, size, color=(255, 255, 255))
        out = BytesIO()
        img.save(out, format="JPEG", quality=85)
    return ContentFile(out.getvalue())


class Category(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(Category, self.name, self.pk, max_length=70)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("store:category", args=[self.slug])

    @classmethod
    def get_or_create_by_name(cls, name):
        """Case-insensitive de-duplication: 'Lab Coats' == 'lab coats'."""
        name = " ".join(name.split())
        slug = slugify(name)
        existing = cls.objects.filter(slug=slug).first()
        if existing:
            return existing, False
        existing = cls.objects.filter(name__iexact=name).first()
        if existing:
            return existing, False
        return cls.objects.create(name=name, slug=slug), True


class ProductQuerySet(models.QuerySet):
    def public(self):
        """Products anyone may see and buy: approved and available."""
        return self.filter(status=Product.Status.APPROVED, available=True)

    def official(self):
        return self.filter(seller__isnull=True)

    def student_listings(self):
        return self.filter(seller__isnull=False)


class Product(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    category = models.ForeignKey(
        Category, related_name="products", on_delete=models.PROTECT
    )
    # seller=None => official CampusMart Store product.
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="listings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Leave empty for an official CampusMart Store product.",
    )
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    image = models.ImageField(upload_to="products/%Y/%m/", blank=True)
    rating = models.DecimalField(
        max_digits=2,
        decimal_places=1,
        default=Decimal("0.0"),
        validators=[MinValueValidator(0), MaxValueValidator(5)],
    )
    stock = models.PositiveIntegerField(default=1)
    is_featured = models.BooleanField(default=False)
    available = models.BooleanField(default=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    rejected_reason = models.CharField(max_length=255, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    objects = ProductQuerySet.as_manager()

    LOW_STOCK_THRESHOLD = 5

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["status", "available", "-created"])]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(Product, self.name, self.pk, max_length=170)
        # Official store products are created by admins: approved immediately.
        if self._state.adding and self.seller_id is None:
            self.status = self.Status.APPROVED
        if self.status == self.Status.APPROVED:
            self.rejected_reason = ""
        # Resize newly uploaded images to 600x600.
        if self.image and not getattr(self.image, "_committed", True):
            resized = resize_to_square(self.image)
            stem = slugify(self.name)[:40] or "product"
            self.image.save(f"{stem}.jpg", resized, save=False)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("store:product", args=[self.slug])

    # Convenience flags used by templates and admin ------------------------
    @property
    def is_official(self):
        return self.seller_id is None

    @property
    def is_public(self):
        return self.status == self.Status.APPROVED and self.available

    @property
    def in_stock(self):
        return self.stock > 0

    @property
    def stock_status(self):
        if self.stock == 0:
            return "out"
        if self.stock <= self.LOW_STOCK_THRESHOLD:
            return "low"
        return "ok"

    @property
    def star_list(self):
        """List of 'full' / 'half' / 'empty' for rendering 5 stars."""
        stars = []
        value = float(self.rating)
        for i in range(1, 6):
            if value >= i:
                stars.append("full")
            elif value >= i - 0.5:
                stars.append("half")
            else:
                stars.append("empty")
        return stars

    def visible_to(self, user):
        """Public products, plus the owner's own pending/rejected listing."""
        if self.is_public:
            return True
        return bool(
            user.is_authenticated
            and (user.is_staff or (self.seller_id and self.seller_id == user.id))
        )
