from django.db import migrations, models
from django.db.models import Count, Q
from django.db.models.functions import Lower

# On Django's own user table, which has no migration of ours to hold it.
UNIQUE_EMAIL = models.UniqueConstraint(
    Lower("email"), condition=~Q(email=""), name="accounts_unique_user_email"
)


def check_duplicates(apps, schema_editor):
    """Stop before changing anything if two accounts share an e-mail."""
    User = apps.get_model("auth", "User")
    duplicates = (
        User.objects.exclude(email="").annotate(lower=Lower("email"))
        .values("lower").annotate(n=Count("pk")).filter(n__gt=1)
    )
    groups = [
        sorted(User.objects.filter(email__iexact=row["lower"]).values_list("pk", flat=True))
        for row in duplicates
    ]
    if groups:
        # IDs only: this message ends up in build logs.
        raise RuntimeError(
            f"Accounts sharing an e-mail address, by user ID: {groups}. Change or "
            "clear the extra e-mails in the admin, then migrate again."
        )


def add(apps, schema_editor):
    schema_editor.add_constraint(apps.get_model("auth", "User"), UNIQUE_EMAIL)


def remove(apps, schema_editor):
    schema_editor.remove_constraint(apps.get_model("auth", "User"), UNIQUE_EMAIL)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_existing_accounts")]
    operations = [
        migrations.RunPython(check_duplicates, migrations.RunPython.noop),
        migrations.RunPython(add, remove),
    ]
