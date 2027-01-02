from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.decorators.cache import never_cache

from . import verification
from .domain_gate import is_allowed_email
from .forms import (
    DUPLICATE_EMAIL,
    EMAIL_TAKEN,
    CollegeEmailForm,
    LoginForm,
    RegisterForm,
    ResetPasswordForm,
    ResetRequestForm,
)
from .students import is_verified_student, mark_verified


def _create_account(form):
    try:
        with transaction.atomic():
            return form.save()
    except IntegrityError:  # the same address signed up a moment ago
        form.add_error("email", DUPLICATE_EMAIL)
        return None


def register(request):
    if request.user.is_authenticated:
        return redirect("store:home")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = _create_account(form)
        if user:
            login(request, user, backend="accounts.backends.EmailBackend")
            messages.success(request, f"Welcome to CampusMart, {user.first_name}!")
            if settings.EMAIL_ENABLED:
                _send_link(request, user.email)
            return redirect("accounts:verify")
    return render(request, "accounts/register.html", {"form": form})


def _send_link(request, college_email):
    try:
        verification.send_link(request, request.user, college_email)
    except verification.TooManyEmails:
        messages.error(
            request, "You can request 3 verification emails per hour. Try again later."
        )
    else:
        messages.info(
            request,
            f"We sent a link to {college_email}. Open it within 24 hours, and check "
            "your spam folder if you can't see it.",
        )


@never_cache
@login_required
def verify(request):
    user = request.user
    if is_verified_student(user):
        return render(request, "accounts/verify.html", {"verified": True})
    initial = {}
    if is_allowed_email(user.email, settings.ALLOWED_COLLEGE_DOMAINS):
        initial["college_email"] = user.email
    form = CollegeEmailForm(request.POST or None, user=user, initial=initial)
    if request.method == "POST" and settings.EMAIL_ENABLED and form.is_valid():
        _send_link(request, form.cleaned_data["college_email"])
        return redirect("accounts:verify")
    return render(request, "accounts/verify.html",
                  {"form": form, "email_enabled": settings.EMAIL_ENABLED})


@never_cache
@login_required
def verify_confirm(request, token):
    """Opened from the e-mail. The login matters: the owner of the address must
    also own the account, or a stranger could get theirs verified by mailing
    someone else. Confirming takes a POST because mail scanners open links."""
    profile = getattr(request.user, "student_profile", None)
    valid = bool(profile and verification.tokens.check_token(profile, token))
    if valid and request.method == "POST":
        if mark_verified(request.user, profile.college_email):
            messages.success(request, "Your college email is verified.")
            return redirect("store:home")
        messages.error(request, EMAIL_TAKEN)
        return redirect("accounts:verify")
    return render(request, "accounts/verify_confirm.html",
                  {"valid": valid, "profile": profile})


def _welcome_back(user):
    return f"Welcome back, {user.first_name}!" if user.first_name else "Welcome back!"


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        messages.success(self.request, _welcome_back(form.get_user()))
        return super().form_valid(form)


class LogoutView(auth_views.LogoutView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You have been logged out.")
        return response


class PasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    form_class = ResetRequestForm
    success_url = reverse_lazy("accounts:login")

    def form_valid(self, form):
        response = super().form_valid(form)
        # Same message whether or not the account exists.
        messages.info(
            self.request,
            "If an account with a password uses that e-mail, we have sent a "
            "reset link to it.",
        )
        return response


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    form_class = ResetPasswordForm
    success_url = reverse_lazy("accounts:login")

    def form_valid(self, form):
        messages.success(self.request, "Password changed. You can log in now.")
        return super().form_valid(form)
