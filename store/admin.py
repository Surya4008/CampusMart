from django import forms
from django.contrib import admin
from django.db.models import Count
from django.utils.html import format_html

from .forms import PhotoField
from .models import Category, Product, ProductImage, Report
from .photos import MAX_PHOTOS


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["full_name", "slug", "icon", "is_active", "product_count"]
    list_editable = ["is_active"]
    list_filter = ["is_active", ("parent", admin.RelatedOnlyFieldListFilter)]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ("name",)}

    def get_queryset(self, request):
        return super().get_queryset(request).grouped().annotate(
            _product_count=Count("products", distinct=True)
            + Count("children__products", distinct=True)
        )

    @admin.display(description="Name", ordering="name")
    def full_name(self, obj):
        return obj.full_name

    @admin.display(description="Products", ordering="_product_count")
    def product_count(self, obj):
        return obj._product_count


class StockStatusFilter(admin.SimpleListFilter):
    title = "stock status"
    parameter_name = "stock_status"

    def lookups(self, request, model_admin):
        return [("out", "Out of stock"), ("low", "Low stock"), ("ok", "In stock")]

    def queryset(self, request, queryset):
        low = Product.LOW_STOCK_THRESHOLD
        if self.value() == "out":
            return queryset.filter(stock=0)
        if self.value() == "low":
            return queryset.filter(stock__gt=0, stock__lte=low)
        if self.value() == "ok":
            return queryset.filter(stock__gt=low)
        return queryset


class PriceFilter(admin.SimpleListFilter):
    title = "price check"
    parameter_name = "price_check"

    def lookups(self, request, model_admin):
        return [("suspicious", "More than 90% off")]

    def queryset(self, request, queryset):
        return queryset.suspicious_price() if self.value() else queryset


class OwnerFilter(admin.SimpleListFilter):
    title = "owner"
    parameter_name = "owner"

    def lookups(self, request, model_admin):
        return [("store", "CampusMart Store"), ("student", "Student listings")]

    def queryset(self, request, queryset):
        if self.value() == "store":
            return queryset.official()
        if self.value() == "student":
            return queryset.student_listings()
        return queryset


class ProductImageForm(forms.ModelForm):
    image = PhotoField(label="Photo")

    class Meta:
        model = ProductImage
        fields = ["image", "order"]


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    form = ProductImageForm
    fields = ["preview", "image", "order"]
    readonly_fields = ["preview"]
    min_num = 1
    max_num = MAX_PHOTOS
    extra = 0

    def get_formset(self, request, obj=None, **kwargs):
        # A product that never had a photo can still be edited without one.
        needs_photo = obj is None or obj.photos.exists()
        return super().get_formset(
            request, obj, validate_min=needs_photo, validate_max=True, **kwargs
        )

    @admin.display(description="Preview")
    def preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="120" alt="">', obj.image.url)
        return "—"


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = [
        "thumbnail", "name", "category", "seller_display", "actual_price",
        "price", "price_check", "stock",
        "stock_badge", "available", "is_featured", "status", "condition", "location",
        "created",
    ]
    list_display_links = ["thumbnail", "name"]
    list_editable = ["price", "stock", "available", "is_featured"]
    list_filter = ["status", PriceFilter, OwnerFilter, StockStatusFilter, "available",
                   "is_featured", "condition", "category"]
    list_select_related = ["category", "seller"]
    search_fields = ["name", "description", "seller__username", "seller__email"]
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ["category_rule", "price_check", "created", "updated"]
    inlines = [ProductImageInline]
    autocomplete_fields = ["category"]
    raw_id_fields = ["seller"]
    actions = [
        "approve_listings", "reject_listings", "make_featured", "make_unfeatured",
        "make_available", "make_unavailable",
    ]
    fieldsets = [
        (None, {"fields": ["name", "slug", "category", "category_rule", "seller", "description",
                           "condition", "location"]}),
        ("Pricing & stock", {"fields": ["actual_price", "price", "price_check", "stock"]}),
        ("Visibility", {"fields": ["available", "is_featured", "status",
                                   "rejected_reason"]}),
        ("Timestamps", {"fields": ["created", "updated"], "classes": ["collapse"]}),
    ]

    @admin.display(description="Image")
    def thumbnail(self, obj):
        if obj.image:
            return format_html(
                '<img src="{}" width="48" height="48" style="object-fit:cover;'
                'border-radius:6px">', obj.image.url
            )
        return "—"

    @admin.display(description="Category rule")
    def category_rule(self, obj):
        return (obj.category_id and obj.category.rule) or "—"

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.sync_cover()

    @admin.display(description="Seller", ordering="seller__email")
    def seller_display(self, obj):
        return (obj.seller.email or obj.seller.username) if obj.seller else "CampusMart Store"

    @admin.display(description="Price check")
    def price_check(self, obj):
        if obj.pk and obj.has_suspicious_price:
            return format_html(
                '<b style="color:#dc3545">{}</b>',
                f"{obj.discount_percent}% off: is the actual price real?",
            )
        return "OK"

    @admin.display(description="Stock status")
    def stock_badge(self, obj):
        colours = {"out": ("#dc3545", "Out of stock"), "low": ("#fd7e14", "Low"),
                   "ok": ("#198754", "OK")}
        colour, label = colours[obj.stock_status]
        return format_html('<b style="color:{}">{}</b>', colour, label)

    @admin.action(description="Approve selected listings")
    def approve_listings(self, request, queryset):
        n = queryset.update(status=Product.Status.APPROVED, rejected_reason="")
        self.message_user(request, f"{n} listing(s) approved and now public.")

    @admin.action(description="Reject selected listings")
    def reject_listings(self, request, queryset):
        n = 0
        for product in queryset:
            product.status = Product.Status.REJECTED
            if not product.rejected_reason:
                product.rejected_reason = (
                    "Did not meet CampusMart listing guidelines. "
                    "Edit the listing and resubmit."
                )
            product.save(update_fields=["status", "rejected_reason", "updated"])
            n += 1
        self.message_user(
            request,
            f"{n} listing(s) rejected. Edit a product to give a specific reason.",
        )

    @admin.action(description="Mark as featured")
    def make_featured(self, request, queryset):
        self.message_user(request, f"{queryset.update(is_featured=True)} featured.")

    @admin.action(description="Remove from featured")
    def make_unfeatured(self, request, queryset):
        self.message_user(request, f"{queryset.update(is_featured=False)} unfeatured.")

    @admin.action(description="Mark as available")
    def make_available(self, request, queryset):
        self.message_user(request, f"{queryset.update(available=True)} available.")

    @admin.action(description="Mark as unavailable")
    def make_unavailable(self, request, queryset):
        self.message_user(request, f"{queryset.update(available=False)} hidden.")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["product", "reason", "reporter", "created", "resolved"]
    list_editable = ["resolved"]
    list_filter = ["resolved", "reason"]
    list_select_related = ["product", "reporter"]
    search_fields = ["product__name", "details"]
    readonly_fields = ["product", "reporter", "reason", "details", "created"]

    def has_add_permission(self, request):
        return False


admin.site.site_header = "CampusMart Admin"
admin.site.site_title = "CampusMart Admin"
admin.site.index_title = "Control centre"
