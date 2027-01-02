"""The e-mailed link that proves someone owns a college address."""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.http import base36_to_int

from .models import StudentProfile
from .throttle import verification_mail

LINK_LIFETIME = timedelta(hours=24)


class CollegeEmailTokenGenerator(PasswordResetTokenGenerator):
    key_salt = "accounts.verification.CollegeEmailTokenGenerator"

    def _make_hash_value(self, profile, timestamp):
        # Stops working once used, or when a link for another address is sent.
        return f"{profile.pk}{profile.college_email}{profile.verified_at}{timestamp}"

    def check_token(self, profile, token):
        # Django checks the signature and its own, longer, reset-link lifetime.
        if not super().check_token(profile, token):
            return False
        created = base36_to_int(token.split("-")[0])
        age = self._num_seconds(self._now()) - created
        return age <= LINK_LIFETIME.total_seconds()


tokens = CollegeEmailTokenGenerator()


class TooManyEmails(Exception):
    pass


def send_link(request, user, college_email):
    if verification_mail.blocked(user.pk):
        raise TooManyEmails
    verification_mail.hit(user.pk)
    profile, _ = StudentProfile.objects.update_or_create(
        user=user, defaults={"college_email": college_email}
    )
    path = reverse("accounts:verify_confirm", args=[tokens.make_token(profile)])
    send_mail(
        f"Verify your college email for {settings.SITE_NAME}",
        render_to_string("accounts/verify_email.txt", {
            "user": user, "url": request.build_absolute_uri(path),
            "SITE_NAME": settings.SITE_NAME,
        }),
        None, [college_email], fail_silently=True,
    )
