"""Bulk-create student accounts from a roll-number roster.

    python manage.py create_student_accounts roster.txt --domain klu.ac.in \
        --output credentials.csv

The roster is a text or CSV file with one roll number per line (first column
is used; a header row such as "roll" is skipped). For each roll number:
email = roll@<domain> (lower-case), which is also the login, and a random
strong password. New credentials are written to the output CSV. Re-running
is safe: existing accounts are skipped and never get a new password unless
--reset-existing is passed.
"""

import csv
import re
import secrets
import string
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.students import generate_username

ROLL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,149}$")
HEADER_WORDS = {"roll", "roll_no", "rollno", "roll number", "roll_number", "username"}


def generate_password(length=14):
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_"
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))
        if (
            any(c.islower() for c in pwd)
            and any(c.isupper() for c in pwd)
            and any(c.isdigit() for c in pwd)
            and any(c in "!@#$%^&*-_" for c in pwd)
        ):
            return pwd


def read_roster(path):
    rolls = []
    seen = set()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.reader(fh):
            if not row:
                continue
            value = row[0].strip()
            if not value or value.startswith("#") or value.lower() in HEADER_WORDS:
                continue
            key = value.lower()
            if key in seen:
                continue
            seen.add(key)
            rolls.append(value)
    return rolls


class Command(BaseCommand):
    help = "Create student accounts from a roll-number roster (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("roster", help="Path to roster .txt/.csv file")
        parser.add_argument(
            "--domain",
            default=None,
            help="E-mail domain (default: STUDENT_EMAIL_DOMAIN setting)",
        )
        parser.add_argument(
            "--output",
            default="student_credentials.csv",
            help="Where to write the new emails/passwords (CSV)",
        )
        parser.add_argument(
            "--reset-existing",
            action="store_true",
            help="Also issue new passwords to accounts that already exist",
        )

    def handle(self, *args, **opts):
        path = Path(opts["roster"])
        if not path.exists():
            raise CommandError(f"Roster file not found: {path}")
        domain = (opts["domain"] or settings.STUDENT_EMAIL_DOMAIN).lstrip("@").lower()
        if not domain or "*" in domain:
            raise CommandError("Give a concrete --domain such as college.edu")

        User = get_user_model()
        rolls = read_roster(path)
        created, reset, skipped, invalid = [], [], [], []

        with transaction.atomic():
            for roll in rolls:
                if not ROLL_RE.match(roll):
                    invalid.append(roll)
                    continue
                email = f"{roll.lower()}@{domain}"
                # Older rosters used the roll number as the username.
                user = (
                    User.objects.filter(email__iexact=email).first()
                    or User.objects.filter(username__iexact=roll).first()
                )
                if user and not opts["reset_existing"]:
                    skipped.append(email)
                    continue
                password = generate_password()
                if user is None:
                    user = User(username=generate_username(), email=email)
                    validate_password(password, user)
                    user.set_password(password)
                    user.save()
                    created.append((email, password))
                else:
                    try:
                        validate_password(password, user)
                    except ValidationError:  # pragma: no cover - very unlikely
                        password = generate_password(18)
                    user.set_password(password)
                    user.save(update_fields=["password"])
                    reset.append((user.email or email, password))

        rows = created + reset
        if rows:
            output = Path(opts["output"])
            with open(output, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(["email", "password"])
                writer.writerows(rows)
            output.chmod(0o600)
            self.stdout.write(f"Credentials written to {output}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {len(created)}, reset {len(reset)}, "
                f"skipped {len(skipped)} existing, {len(invalid)} invalid."
            )
        )
        for roll in invalid:
            self.stderr.write(f"Invalid roll number skipped: {roll!r}")
