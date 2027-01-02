"""django-allauth adapter enforcing the college domain gate."""

from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect

from .domain_gate import is_allowed_email
from .students import generate_username, verified_owner


def sociallogin_email(sociallogin):
    """The address Google reported, not the one on the CampusMart account."""
    email = (sociallogin.account.extra_data or {}).get("email", "")
    if not email and sociallogin.email_addresses:
        email = sociallogin.email_addresses[0].email
    return email.strip()


def _email_verified(sociallogin):
    extra = sociallogin.account.extra_data or {}
    # Google returns email_verified (OIDC) or verified_email (legacy API).
    for key in ("email_verified", "verified_email"):
        if key in extra:
            return extra[key] in (True, "true", "True", 1)
    return any(a.verified for a in sociallogin.email_addresses)


def is_college_login(sociallogin):
    """Google vouches for an address at one of ALLOWED_COLLEGE_DOMAINS."""
    return _email_verified(sociallogin) and is_allowed_email(
        sociallogin_email(sociallogin), settings.ALLOWED_COLLEGE_DOMAINS
    )


class CollegeSocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_allowed(self, sociallogin):
        email = sociallogin_email(sociallogin)
        return bool(email) and is_allowed_email(email) and _email_verified(sociallogin)

    def deny(self, request, sociallogin):
        email = sociallogin_email(sociallogin) or "that account"
        messages.error(
            request,
            f"Sign-in with {email} is not allowed. Please use your college "
            "Google account.",
        )
        raise ImmediateHttpResponse(redirect("accounts:login"))

    def pre_social_login(self, request, sociallogin):
        # Runs for every Google login, new or returning: fail closed.
        if not self.is_allowed(sociallogin):
            self.deny(request, sociallogin)
        email = sociallogin_email(sociallogin)
        owner = verified_owner(email)
        if not request.user.is_authenticated and not sociallogin.account.pk and owner:
            # This college address belongs to an account with another login e-mail.
            sociallogin.connect(request, owner)
        user = sociallogin.user
        if user and user.pk:
            self._keep_password(user, email, trusted=user == owner)
        super().pre_social_login(request, sociallogin)

    def _keep_password(self, user, email, trusted):
        """Google login normally removes a password set by someone who never
        proved they own the address. Keep it for everyone except accounts that
        signed up with a password and are still unconfirmed: a stranger could
        have made those with this student's address.
        """
        profile = getattr(user, "student_profile", None)
        if not trusted and (
            user.email.lower() != email.lower()
            or (profile and profile.signup_unconfirmed)
        ):
            return
        if not EmailAddress.objects.filter(email__iexact=email).exists():
            EmailAddress.objects.create(
                user=user, email=email.lower(), verified=True, primary=True
            )

    def is_open_for_signup(self, request, sociallogin):
        return self.is_allowed(sociallogin)

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        user.username = generate_username()
        return user
