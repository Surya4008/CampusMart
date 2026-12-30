from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from store.tests.factories import PASSWORD, make_user

User = get_user_model()

GOOGLE_PROVIDERS = {
    "google": {
        "SCOPE": ["profile", "email"],
        "APPS": [{"client_id": "test-id", "secret": "test-secret", "key": ""}],
    }
}


def reg_data(**extra):
    data = {
        "username": "newstudent",
        "email": "newstudent@klu.ac.in",
        "first_name": "New",
        "last_name": "Student",
        "password1": "Tr1cky-Campus-Pass",
        "password2": "Tr1cky-Campus-Pass",
    }
    data.update(extra)
    return data


@override_settings(REGISTRATION_ALLOWED_DOMAINS=["klu.ac.in"])
class RegistrationTests(TestCase):
    url = reverse("accounts:register")

    def test_register_creates_and_logs_in(self):
        r = self.client.post(self.url, reg_data())
        self.assertRedirects(r, reverse("store:home"))
        user = User.objects.get(username="newstudent")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_short_password_rejected(self):
        r = self.client.post(self.url, reg_data(password1="Ab1!", password2="Ab1!"))
        self.assertFalse(User.objects.exists())
        self.assertIn("password2", r.context["form"].errors)

    def test_common_password_rejected(self):
        self.client.post(self.url, reg_data(password1="password123",
                                            password2="password123"))
        self.assertFalse(User.objects.exists())

    def test_numeric_password_rejected(self):
        r = self.client.post(self.url, reg_data(password1="83749261058",
                                                password2="83749261058"))
        self.assertFalse(User.objects.exists())
        self.assertIn("entirely numeric", str(r.context["form"].errors))

    def test_duplicate_email_rejected(self):
        make_user("taken", email="newstudent@klu.ac.in")
        r = self.client.post(self.url, reg_data(email="NEWSTUDENT@klu.ac.in"))
        self.assertIn("email", r.context["form"].errors)

    def test_non_college_email_rejected(self):
        for email in ("x@gmail.com", "x@klu.ac.in.evil.com", "x@fakeklu.ac.in"):
            r = self.client.post(self.url, reg_data(email=email))
            self.assertIn("email", r.context["form"].errors)
        self.assertFalse(User.objects.exists())

    def test_authenticated_user_redirected(self):
        self.client.force_login(make_user())
        self.assertRedirects(self.client.get(self.url), reverse("store:home"))


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = make_user("asha")

    def test_login_success(self):
        r = self.client.post(reverse("accounts:login"),
                             {"username": "asha", "password": PASSWORD})
        self.assertRedirects(r, reverse("store:home"))
        self.assertIn("_auth_user_id", self.client.session)

    def test_login_wrong_password(self):
        r = self.client.post(reverse("accounts:login"),
                             {"username": "asha", "password": "nope-nope-nope"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_next_redirect(self):
        r = self.client.post(reverse("accounts:login") + "?next=/seller/",
                             {"username": "asha", "password": PASSWORD,
                              "next": "/seller/"})
        self.assertRedirects(r, "/seller/")

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        r = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(r, reverse("store:home"))
        self.assertNotIn("_auth_user_id", self.client.session)


class GoogleButtonTests(TestCase):
    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_hidden_when_not_configured(self):
        r = self.client.get(reverse("accounts:login"))
        self.assertNotContains(r, "Continue with College Google Account")

    @override_settings(GOOGLE_LOGIN_ENABLED=True,
                       SOCIALACCOUNT_PROVIDERS=GOOGLE_PROVIDERS)
    def test_shown_when_configured(self):
        r = self.client.get(reverse("accounts:login"))
        self.assertContains(r, "Continue with College Google Account")
        self.assertContains(r, "/accounts/google/login/")

    def test_callback_route_exists(self):
        self.assertEqual(reverse("google_callback"), "/accounts/google/login/callback/")

    def test_allauth_local_account_pages_disabled(self):
        # Classic auth lives under /auth/; allauth is social-only.
        self.assertEqual(self.client.get("/accounts/signup/").status_code, 404)


class PasswordResetTests(TestCase):
    url = reverse("accounts:password_reset")

    def test_full_reset(self):
        user = make_user("asha", email="asha@klu.ac.in")
        self.assertContains(self.client.get(reverse("accounts:login")), self.url)
        r = self.client.post(self.url, {"email": "asha@klu.ac.in"})
        self.assertRedirects(r, reverse("accounts:login"))
        link = next(line for line in mail.outbox[0].body.splitlines()
                    if line.startswith("http"))
        self.assertTrue(link.startswith("http://testserver/auth/password-reset/"))
        r = self.client.get(link, follow=True)
        self.assertContains(r, "Choose a new password")
        new = "An0ther-Campus-Pass"
        r = self.client.post(r.request["PATH_INFO"],
                             {"new_password1": new, "new_password2": new})
        self.assertRedirects(r, reverse("accounts:login"))
        user.refresh_from_db()
        self.assertTrue(user.check_password(new))
        self.assertContains(self.client.get(link, follow=True), "no longer works")

    def test_unknown_email_gets_same_response(self):
        r = self.client.post(self.url, {"email": "ghost@klu.ac.in"})
        self.assertRedirects(r, reverse("accounts:login"))
        self.assertEqual(mail.outbox, [])
