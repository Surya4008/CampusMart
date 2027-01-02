from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


class StudentProfile(models.Model):
    """What CampusMart knows about a user beyond Django's own user table.

    Accounts made before this existed have no row, which means "not verified".
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, related_name="student_profile",
        on_delete=models.CASCADE,
    )
    # Separate from the login e-mail, although usually the same address.
    college_email = models.EmailField(blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    # Signed up with a password, and nobody has shown they own the login e-mail.
    signup_unconfirmed = models.BooleanField(default=False, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("college_email"), condition=Q(verified_at__isnull=False),
                name="accounts_one_account_per_college_email",
            )
        ]

    def __str__(self):
        return f"Student profile #{self.pk}"


class Attempt(models.Model):
    """One event counted by a limit in throttle.py. The key is a hash."""

    action = models.CharField(max_length=20)
    key = models.CharField(max_length=64)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["action", "key", "created"])]
