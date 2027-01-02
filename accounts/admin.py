"""Users are managed with Django's built-in UserAdmin (search, staff flags,
groups and the "change password" form for manual resets). We only add what
matters for CampusMart."""

from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.db.models import Count

from .forms import DUPLICATE_EMAIL
from .models import StudentProfile
from .students import is_verified_student

User = get_user_model()

admin.site.unregister(User)


class UserForm(UserChangeForm):
    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        others = User.objects.exclude(pk=self.instance.pk)
        if email and others.filter(email__iexact=email).exists():
            raise forms.ValidationError(DUPLICATE_EMAIL)
        return email


class StudentProfileInline(admin.StackedInline):
    """Setting "verified at" by hand verifies a student without an e-mail."""

    model = StudentProfile
    extra = 0


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = UserForm
    inlines = [StudentProfileInline]
    list_display = ["username", "email", "first_name", "last_name", "verified",
                    "is_staff", "is_active", "listing_count", "date_joined"]
    list_select_related = ["student_profile"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_listings=Count("listings"))

    @admin.display(description="Listings", ordering="_listings")
    def listing_count(self, obj):
        return obj._listings

    @admin.display(description="Verified", boolean=True)
    def verified(self, obj):
        return is_verified_student(obj)
