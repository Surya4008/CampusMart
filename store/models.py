"""Catalog models: categories and products (official + student listings)."""

from decimal import ROUND_FLOOR, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Case, Count, Exists, F, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Cast, Coalesce
from django.urls import reverse
from django.utils.text import slugify

from .money import rupees
from .photos import MAX_PHOTOS, process_photo


# The files in static/img/categories/, without ".svg". A new category whose slug
# matches one gets that icon.
CATEGORY_ICONS = [
    "beauty", "books", "clothing", "dorm-essentials", "electronics", "furniture",
    "health-wellness", "mobiles", "sports", "stationery",
]


def category_icon_choices():
    return [(name, name.replace("-", " ").capitalize()) for name in CATEGORY_ICONS]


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


def store_new_photo(field_file, product_name):
    """Process a newly assigned photo and write it to storage."""
    if field_file and not field_file._committed:
        stem = slugify(product_name)[:40] or "product"
        field_file.save(f"{stem}.jpg", process_photo(field_file.file), save=False)
        return True
    return False


def count_of(queryset, group_by):
    """A subquery that counts `queryset` rows, 0 when there are none."""
    counted = queryset.order_by().values(group_by).annotate(n=Count("pk")).values("n")
    return Coalesce(Subquery(counted), 0)


class CategoryQuerySet(models.QuerySet):
    def active(self):
        """Hiding a category hides its subcategories too."""
        return self.filter(
            Q(parent__isnull=True) | Q(parent__is_active=True), is_active=True
        )

    def grouped(self):
        """Each category followed by its subcategories."""
        return self.select_related("parent").order_by(
            Coalesce("parent__name", "name"), F("parent").asc(nulls_first=True), "name"
        )

    def with_own_counts(self, products):
        """Adds own_count: matching products, not counting subcategories."""
        return self.annotate(own_count=count_of(
            products.filter(category=OuterRef("pk")), "category"
        ))

    def tree(self):
        """Active top categories that have live products, for menus.

        Each has .subcategories (with live products) and .live_count, which
        includes them. One query.
        """
        rows = list(
            self.active().grouped().with_own_counts(Product.objects.public())
        )
        top = {c.pk: c for c in rows if c.parent_id is None}
        for category in top.values():
            category.live_count = category.own_count
            category.subcategories = []
        for child in rows:
            if child.parent_id in top and child.own_count:
                child.live_count = child.own_count
                child.parent = top[child.parent_id]
                child.parent.live_count += child.own_count
                child.parent.subcategories.append(child)
        return [c for c in top.values() if c.live_count]


class Category(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)
    is_active = models.BooleanField(
        "active", default=True,
        help_text="Untick to hide it from menus, filters and the sell form. "
                  "Its products stay in the shop.",
    )
    icon = models.CharField(
        max_length=40, blank=True, choices=category_icon_choices
    )
    selling_rule = models.CharField(
        max_length=300, blank=True,
        help_text="Shown on the sell form when this category is chosen. "
                  "Subcategories use their parent's rule unless they have one.",
    )
    parent = models.ForeignKey(
        "self", related_name="children", on_delete=models.PROTECT,
        null=True, blank=True, limit_choices_to={"parent__isnull": True},
        help_text="Leave empty for a main category.",
    )

    objects = CategoryQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.parent_id is None:
            return
        if self.pk and self.parent_id == self.pk:
            raise ValidationError({"parent": "A category can't be its own parent."})
        if self.parent.parent_id is not None:
            raise ValidationError(
                {"parent": f"{self.parent} is a subcategory, so it can't have its own."}
            )
        if self.pk and self.children.exists():
            raise ValidationError(
                {"parent": "This category has subcategories, so it can't become one."}
            )

    @property
    def full_name(self):
        return f"{self.parent.name} › {self.name}" if self.parent_id else self.name

    @property
    def shown_icon(self):
        return self.icon or (self.parent.icon if self.parent_id else "")

    @property
    def rule(self):
        return self.selling_rule or (self.parent.selling_rule if self.parent_id else "")

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(Category, self.name, self.pk, max_length=70)
        if self._state.adding and not self.icon and self.slug in CATEGORY_ICONS:
            self.icon = self.slug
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
    SORT_FIELDS = {"price_asc": "price", "price_desc": "-price"}

    def public(self):
        """Products anyone may see and buy: approved and available."""
        return self.filter(status=Product.Status.APPROVED, available=True)

    def official(self):
        return self.filter(seller__isnull=True)

    def student_listings(self):
        return self.filter(seller__isnull=False)

    def featured(self):
        """Featured products that can actually be bought."""
        return self.public().filter(is_featured=True, stock__gt=0)

    def in_category(self, category):
        """Products of a category and of its subcategories."""
        return self.filter(Q(category=category) | Q(category__parent=category))

    def for_cards(self, user):
        """Everything product cards show, without extra queries per card."""
        likes = Like.objects.filter(product=OuterRef("pk"))
        liked = (
            Exists(likes.filter(user=user)) if user.is_authenticated else Value(False)
        )
        return (
            self.select_related("category__parent", "seller__student_profile")
            .prefetch_related("photos")
            .annotate(like_count=count_of(likes, "product"), liked=liked)
        )

    def suspicious_price(self):
        """More than 90% off: the actual price may be made up."""
        return self.filter(actual_price__gt=F("price") * 10)

    def matching(self, query="", category=None, condition=None, min_price=None,
                 max_price=None, in_stock=False):
        products = self
        for term in query.split():
            products = products.filter(
                Q(name__icontains=term) | Q(description__icontains=term)
            )
        if category:
            products = products.in_category(category)
        if condition:
            products = products.filter(condition=condition)
        if min_price is not None:
            products = products.filter(price__gte=min_price)
        if max_price is not None:
            products = products.filter(price__lte=max_price)
        if in_stock:
            products = products.filter(stock__gt=0)
        return products

    def sorted_for_shop(self, sort=None):
        """In-stock items first, then by price, discount or newest (the default)."""
        sold_out_last = Case(When(stock__gt=0, then=Value(0)), default=Value(1))
        if sort == "discount":
            actual = Cast("actual_price", models.FloatField())
            price = Cast("price", models.FloatField())
            fields = [Case(
                When(actual_price__gt=F("price"), then=(actual - price) / actual),
                default=Value(0.0),
            ).desc()]
        else:
            fields = [self.SORT_FIELDS[sort]] if sort in self.SORT_FIELDS else []
        return self.order_by(sold_out_last, *fields, "-created", "-pk")


class Product(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class Condition(models.TextChoices):
        NEW = "new", "Brand new"
        LIKE_NEW = "like_new", "Like new"
        GOOD = "good", "Good"
        FAIR = "fair", "Fair"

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
    # Optional here for official store items; required on the student form.
    location = models.CharField(max_length=120, blank=True)
    condition = models.CharField(max_length=10, choices=Condition.choices)
    # Empty on listings made before discounts existed.
    actual_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="The original price or MRP.",
    )
    price = models.DecimalField(
        "current price",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    # The cover: a copy of the first ProductImage, so that lists, the cart and
    # chat need no extra query. Change photos with set_photos().
    image = models.ImageField(
        upload_to="products/%Y/%m/", blank=True, editable=False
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
        constraints = [
            models.CheckConstraint(
                condition=Q(actual_price__isnull=True) | Q(actual_price__gte=F("price")),
                name="actual_price_not_below_price",
            )
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.actual_price and self.price and self.actual_price < self.price:
            raise ValidationError({
                "price": "The current price can't be more than the actual price "
                         f"({rupees(self.actual_price)})."
            })

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(Product, self.name, self.pk, max_length=170)
        # Official store products are created by admins: approved immediately.
        if self._state.adding and self.seller_id is None:
            self.status = self.Status.APPROVED
        if self.status == self.Status.APPROVED:
            self.rejected_reason = ""
        new_cover = store_new_photo(self.image, self.name)
        super().save(*args, **kwargs)
        if new_cover:
            self.photos.update_or_create(order=0, defaults={"image": self.image.name})
        else:
            self.adopt_cover()

    def get_absolute_url(self):
        return reverse("store:product", args=[self.slug])

    # Photos ---------------------------------------------------------------
    def adopt_cover(self):
        """Give a product that only has a cover its first ProductImage."""
        if self.image and not self.photos.exists():
            self.photos.create(order=0, image=self.image.name)

    def sync_cover(self):
        first = self.photos.first()
        name = first.image.name if first else ""
        if name != self.image.name:
            self.image = name
            Product.objects.filter(pk=self.pk).update(image=name)

    @transaction.atomic
    def set_photos(self, photos):
        """Replace the photos: ProductImages to keep and new files, in order."""
        if not 1 <= len(photos) <= MAX_PHOTOS:
            raise ValueError(f"A product has 1 to {MAX_PHOTOS} photos.")
        kept = [p.pk for p in photos if isinstance(p, ProductImage)]
        self.photos.exclude(pk__in=kept).delete()
        for order, photo in enumerate(photos):
            if isinstance(photo, ProductImage):
                self.photos.filter(pk=photo.pk).update(order=order)
            else:
                self.photos.create(order=order, image=photo)
        self.sync_cover()

    @property
    def gallery(self):
        """Everything to show on the product page; each item has an .image."""
        return list(self.photos.all()) or ([self] if self.image else [])

    # Price ----------------------------------------------------------------
    @property
    def discount_percent(self):
        """Whole percent off, rounded down. 0 means there is nothing to show."""
        if not self.actual_price or self.actual_price <= self.price:
            return 0
        percent = (self.actual_price - self.price) * 100 / self.actual_price
        return int(percent.to_integral_value(ROUND_FLOOR))

    @property
    def has_suspicious_price(self):
        return bool(self.actual_price and self.actual_price > self.price * 10)

    # Likes ----------------------------------------------------------------
    def toggle_like(self, user):
        """Like or unlike. Returns whether the user likes it now."""
        if self.likes.filter(user=user).delete()[0]:
            return False
        self.likes.get_or_create(user=user)
        return True

    # Convenience flags used by templates and admin ------------------------
    @property
    def is_official(self):
        return self.seller_id is None

    @property
    def is_public(self):
        return self.status == self.Status.APPROVED and self.available

    def is_sold_by(self, user):
        # Official products have no seller, so nobody "owns" those.
        return bool(user.is_authenticated and self.seller_id
                    and self.seller_id == user.pk)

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

    def visible_to(self, user):
        """Public products, plus the owner's own pending/rejected listing."""
        if self.is_public:
            return True
        return bool(
            user.is_authenticated and (user.is_staff or self.is_sold_by(user))
        )


class ProductImage(models.Model):
    """One photo of a product. The first one is the cover."""

    product = models.ForeignKey(
        Product, related_name="photos", on_delete=models.CASCADE
    )
    image = models.ImageField("photo", upload_to="products/%Y/%m/")
    order = models.PositiveSmallIntegerField(
        default=0, help_text="The lowest number is the cover."
    )

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "photo"

    def __str__(self):
        return f"{self.product}: photo {self.order + 1}"

    def save(self, *args, **kwargs):
        store_new_photo(self.image, self.product.name)
        super().save(*args, **kwargs)


class Like(models.Model):
    """Only the number of likes is ever shown, never who they are from."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="likes", on_delete=models.CASCADE
    )
    product = models.ForeignKey(Product, related_name="likes", on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"], name="one_like_per_student"
            )
        ]

    def __str__(self):
        return f"Like #{self.pk}"


class Report(models.Model):
    """A student telling the admins about a listing that breaks the rules."""

    class Reason(models.TextChoices):
        MEDICINE = "medicine", "Prohibited item: medicine"
        PROHIBITED = "prohibited", "Prohibited item: something else"
        MISLEADING = "misleading", "Wrong or misleading details"
        SCAM = "scam", "Scam or fraud"
        OTHER = "other", "Something else"

    product = models.ForeignKey(
        Product, related_name="reports", on_delete=models.CASCADE
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="reports", on_delete=models.CASCADE
    )
    reason = models.CharField(max_length=12, choices=Reason.choices)
    details = models.TextField("more details", max_length=1000, blank=True)
    resolved = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "reporter"], name="one_report_per_student"
            )
        ]

    def __str__(self):
        return f"{self.product}: {self.get_reason_display()}"
