from django.conf import settings
from django.db import migrations
from django.utils import timezone

from accounts.domain_gate import is_allowed_email


def forwards(apps, schema_editor):
    """Tidy stored e-mails, and count earlier Google logins as verified."""
    User = apps.get_model("auth", "User")
    StudentProfile = apps.get_model("accounts", "StudentProfile")
    SocialAccount = apps.get_model("socialaccount", "SocialAccount")

    for user in User.objects.exclude(email=""):
        name, at, domain = user.email.strip().rpartition("@")
        email = f"{name}{at}{domain.lower()}"
        if email != user.email:
            User.objects.filter(pk=user.pk).update(email=email)

    for account in SocialAccount.objects.filter(provider="google").order_by("pk"):
        data = account.extra_data or {}
        email = (data.get("email") or "").strip()
        proven = data.get("email_verified", data.get("verified_email"))
        if proven not in (True, "true", "True", 1) or not is_allowed_email(
            email, settings.ALLOWED_COLLEGE_DOMAINS
        ):
            continue
        if StudentProfile.objects.filter(college_email__iexact=email).exists():
            continue
        StudentProfile.objects.get_or_create(
            user_id=account.user_id,
            defaults={"college_email": email, "verified_at": timezone.now()},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("socialaccount", "0006_alter_socialaccount_extra_data"),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
