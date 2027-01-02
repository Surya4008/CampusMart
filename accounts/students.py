"""Names shown to others, and who counts as a verified student."""

import secrets
import string
from functools import wraps

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect
from django.utils import timezone

from .models import StudentProfile

USERNAME_ALPHABET = string.ascii_lowercase + string.digits


def generate_username():
    """A random internal name. It says nothing about the person."""
    User = get_user_model()
    while True:
        name = "u" + "".join(secrets.choice(USERNAME_ALPHABET) for _ in range(15))
        if not User.objects.filter(username=name).exists():
            return name


def display_name(user):
    """'Priya S.': the only name other users see. Never the username or e-mail."""
    first = user.first_name.strip()
    last = user.last_name.strip()
    if not first or "@" in first:
        return "Student"
    return f"{first} {last[0].upper()}." if last else first


def is_verified_student(user):
    profile = getattr(user, "student_profile", None)
    return bool(profile and profile.verified_at)


def can_trade(user):
    """May sell, chat and check out. Staff are never blocked."""
    return user.is_authenticated and (user.is_staff or is_verified_student(user))


def verified_student_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not can_trade(request.user):
            return redirect("accounts:verify")
        return view(request, *args, **kwargs)
    return wrapper


def verified_owner(college_email):
    """The account that has verified this college e-mail, if any."""
    profile = StudentProfile.objects.select_related("user").filter(
        college_email__iexact=college_email, verified_at__isnull=False
    ).first()
    return profile and profile.user


def mark_verified(user, college_email):
    """Record a proven college e-mail. False if another account already has it."""
    profile, _ = StudentProfile.objects.get_or_create(user=user)
    if profile.verified_at is None:
        profile.college_email = college_email
        profile.verified_at = timezone.now()
    if user.email.lower() == college_email.lower():
        profile.signup_unconfirmed = False
    try:
        with transaction.atomic():
            profile.save()
    except IntegrityError:
        return False
    user.student_profile = profile  # replace a cached, unverified one
    return True
