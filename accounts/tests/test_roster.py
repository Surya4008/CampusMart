import csv
import os
import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from accounts.management.commands.create_student_accounts import generate_password
from store.tests.factories import make_user

User = get_user_model()


@override_settings(STUDENT_EMAIL_DOMAIN="klu.ac.in")
class RosterCommandTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.out = self.dir / "creds.csv"

    def tearDown(self):
        self.tmp.cleanup()

    def roster(self, *lines):
        path = self.dir / "roster.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def run_cmd(self, roster, *args):
        stdout, stderr = StringIO(), StringIO()
        call_command("create_student_accounts", str(roster), "--output",
                     str(self.out), *args, stdout=stdout, stderr=stderr)
        return stdout.getvalue(), stderr.getvalue()

    def read_creds(self):
        with open(self.out, newline="") as fh:
            return list(csv.DictReader(fh))

    def test_creates_accounts_and_exports_csv(self):
        self.run_cmd(self.roster("roll", "21CS001", "21CS002"), "--domain", "klu.ac.in")
        user = User.objects.get(email="21cs001@klu.ac.in")
        self.assertEqual(user.email, "21cs001@klu.ac.in")
        rows = self.read_creds()
        self.assertEqual([r["email"] for r in rows],
                         ["21cs001@klu.ac.in", "21cs002@klu.ac.in"])
        self.assertTrue(user.check_password(rows[0]["password"]))

    def test_credentials_file_is_private(self):
        self.run_cmd(self.roster("21CS001"))
        self.assertEqual(os.stat(self.out).st_mode & 0o777, 0o600)

    @override_settings(STUDENT_EMAIL_DOMAIN="college.edu")
    def test_default_domain_from_settings(self):
        self.run_cmd(self.roster("A100"))
        self.assertEqual(User.objects.get().email, "a100@college.edu")

    def test_idempotent_rerun(self):
        roster = self.roster("21CS001", "21CS002")
        self.run_cmd(roster)
        first_hash = User.objects.get(email="21cs001@klu.ac.in").password
        self.out.unlink()
        out, _ = self.run_cmd(roster)
        self.assertIn("Created 0", out)
        self.assertIn("skipped 2", out)
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(User.objects.get(email="21cs001@klu.ac.in").password, first_hash)
        self.assertFalse(self.out.exists())

    def test_rerun_with_new_rolls_only_exports_new(self):
        self.run_cmd(self.roster("21CS001"))
        self.run_cmd(self.roster("21CS001", "21CS003"))
        self.assertEqual([r["email"] for r in self.read_creds()],
                         ["21cs003@klu.ac.in"])

    def test_duplicates_blank_and_comments_skipped(self):
        self.run_cmd(self.roster("21CS001", "", "# comment", "21cs001", "21CS001"))
        self.assertEqual(User.objects.count(), 1)

    def test_invalid_roll_reported(self):
        _, err = self.run_cmd(self.roster("21CS001", "bad roll!"))
        self.assertIn("bad roll!", err)
        self.assertEqual(User.objects.count(), 1)

    def test_reset_existing(self):
        make_user("21cs001", email="21cs001@klu.ac.in")  # from an older roster
        old = User.objects.get(email="21cs001@klu.ac.in").password
        self.run_cmd(self.roster("21CS001"), "--reset-existing")
        rows = self.read_creds()
        user = User.objects.get(email="21cs001@klu.ac.in")
        self.assertNotEqual(user.password, old)
        self.assertTrue(user.check_password(rows[0]["password"]))

    def test_missing_file(self):
        with self.assertRaises(CommandError):
            call_command("create_student_accounts", str(self.dir / "nope.csv"))

    def test_wildcard_domain_rejected(self):
        with self.assertRaises(CommandError):
            self.run_cmd(self.roster("21CS001"), "--domain", "*.ac.in")

    def test_generated_passwords_are_strong(self):
        for _ in range(20):
            pwd = generate_password()
            self.assertGreaterEqual(len(pwd), 14)
            validate_password(pwd)

    def test_student_can_log_in_with_exported_password(self):
        self.run_cmd(self.roster("21CS001"))
        row = self.read_creds()[0]
        self.assertTrue(self.client.login(username=row["email"],
                                          password=row["password"]))
