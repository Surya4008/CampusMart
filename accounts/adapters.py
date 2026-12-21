"""django-allauth adapter enforcing the college domain gate."""

from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib import messages
from django.shortcuts import redirect

from .domain_gate import is_allowed_email, username_from_email


def _sociallogin_email(sociallogin):
    email = ""
    if sociallogin.user is not None:
        email = sociallogin.user.email or ""
    if not email:
        for address in sociallogin.email_addresses:
            email = address.email
            break
    if not email:
        email = (sociallogin.account.extra_data or {}).get("email", "")
    return email.strip()


def _email_verified(sociallogin):
    extra = sociallogin.account.extra_data or {}
    # Google returns email_verified (OIDC) or verified_email (legacy API).
    for key in ("email_verified", "verified_email"):
        if key in extra:
            return extra[key] in (True, "true", "True", 1)
    return any(a.verified for a in sociallogin.email_addresses)


class CollegeSocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_allowed(self, sociallogin):
        email = _sociallogin_email(sociallogin)
        return bool(email) and is_allowed_email(email) and _email_verified(sociallogin)

    def deny(self, request, sociallogin):
        email = _sociallogin_email(sociallogin) or "that account"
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
        super().pre_social_login(request, sociallogin)

    def is_open_for_signup(self, request, sociallogin):
        return self.is_allowed(sociallogin)

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        user.username = username_from_email(user.email or data.get("email", ""))
        return user
