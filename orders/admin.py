from django.contrib import admin

from .models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    fields = ["product_name", "product", "seller", "unit_price", "quantity",
              "line_total"]
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Line total (₹)")
    def line_total(self, obj):
        return obj.line_total


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "full_name", "total", "status", "created"]
    list_display_links = ["id", "user"]
    list_editable = ["status"]
    list_filter = ["status", "created"]
    date_hierarchy = "created"
    search_fields = ["id", "user__username", "full_name", "email", "phone"]
    readonly_fields = ["user", "total", "created", "updated"]
    inlines = [OrderItemInline]
    list_select_related = ["user"]
    fieldsets = [
        (None, {"fields": ["user", "status", "total"]}),
        ("Shipping", {"fields": ["full_name", "email", "address", "city",
                                 "postal_code", "phone"]}),
        ("Timestamps", {"fields": ["created", "updated"]}),
    ]
