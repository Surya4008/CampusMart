"""Orders with snapshot line items, so history survives product edits/deletion."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from .numbers import generate_order_number


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        SHIPPED = "shipped", "Shipped"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    # What customers see and use in URLs; the database id stays internal.
    number = models.CharField(
        "order number", max_length=20, unique=True, editable=False
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="orders", on_delete=models.CASCADE
    )
    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=80)
    postal_code = models.CharField(max_length=12)
    phone = models.CharField(max_length=20)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"Order {self.number}"

    def get_absolute_url(self):
        return reverse("orders:detail", args=[self.number])

    def save(self, *args, **kwargs):
        """Return stock on cancellation; take it again if un-cancelled."""
        if self._state.adding and not self.number:
            return self._save_with_new_number(*args, **kwargs)
        fields = kwargs.get("update_fields")
        if self._state.adding or (fields is not None and "status" not in fields):
            return super().save(*args, **kwargs)
        with transaction.atomic():
            # Lock the row so two simultaneous saves can't restock twice.
            previous = (
                Order.objects.select_for_update()
                .filter(pk=self.pk)
                .values_list("status", flat=True)
                .first()
            )
            was_cancelled = previous == self.Status.CANCELLED
            is_cancelled = self.status == self.Status.CANCELLED
            if previous is not None and was_cancelled != is_cancelled:
                self._move_stock(restore=is_cancelled)
            return super().save(*args, **kwargs)

    def _save_with_new_number(self, *args, **kwargs):
        for _ in range(10):
            self.number = generate_order_number(timezone.localdate())
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                # Retry only if the number was taken; other errors are real.
                if not Order.objects.filter(number=self.number).exists():
                    raise
        raise RuntimeError("Could not generate a unique order number.")

    def _move_stock(self, restore):
        from store.models import Product

        for item in self.items.filter(product__isnull=False):
            products = Product.objects.filter(pk=item.product_id)
            if restore:
                products.update(stock=F("stock") + item.quantity)
            elif not products.filter(stock__gte=item.quantity).update(
                stock=F("stock") - item.quantity
            ):
                raise ValidationError(self._no_stock_message(item))

    @staticmethod
    def _no_stock_message(item):
        return f"Can't reopen this order: not enough “{item.product_name}” in stock."

    def clean(self):
        """Show a form error in the admin when an order can't be reopened."""
        super().clean()
        if self.pk is None or self.status == self.Status.CANCELLED:
            return
        if Order.objects.filter(pk=self.pk, status=self.Status.CANCELLED).exists():
            for item in self.items.filter(product__isnull=False).select_related(
                "product"
            ):
                if item.product.stock < item.quantity:
                    raise ValidationError(self._no_stock_message(item))

    def recalculate_total(self):
        self.total = sum((item.line_total for item in self.items.all()), Decimal("0"))
        return self.total

    @property
    def status_badge(self):
        return {
            "pending": "warning",
            "paid": "info",
            "shipped": "primary",
            "delivered": "success",
            "cancelled": "secondary",
        }.get(self.status, "secondary")


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(
        "store.Product",
        related_name="order_items",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    # Snapshot of who sold it, so the seller's Orders tab survives deletion.
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="sold_items",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    product_name = models.CharField(max_length=150)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"

    @property
    def line_total(self):
        return self.unit_price * self.quantity
