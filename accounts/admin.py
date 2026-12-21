"""Users are managed with Django's built-in UserAdmin (search, staff flags,
groups and the "change password" form for manual resets). We only add a few
columns that matter for CampusMart."""

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db.models import Count

User = get_user_model()

admin.site.unregister(User)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ["username", "email", "first_name", "last_name", "is_staff",
                    "is_active", "listing_count", "date_joined"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_listings=Count("listings"))

    @admin.display(description="Listings", ordering="_listings")
    def listing_count(self, obj):
        return obj._listings
