from unittest import mock
from urllib.parse import parse_qs, urlparse

from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.views import GoogleOAuth2Adapter
from allauth.socialaccount.providers.oauth2.client import OAuth2Client
from django.contrib.auth import get_user_model
from django.contrib.sites.models import Site
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.students import is_verified_student, mark_verified
from store.tests.factories import PASSWORD, make_user

from .test_auth import GOOGLE_PROVIDERS

User = get_user_model()


@override_settings(GOOGLE_LOGIN_ENABLED=True, GOOGLE_ALLOWED_DOMAINS=["klu.ac.in"],
                   SOCIALACCOUNT_PROVIDERS=GOOGLE_PROVIDERS)
class GoogleLoginTests(TestCase):
    def google_login(self, email, verified=True, uid="g-1", start=""):
        """Run the real redirect and callback; only Google's replies are faked."""
        r = self.client.post("/accounts/google/login/" + start)
        state = parse_qs(urlparse(r["Location"]).query)["state"][0]
        profile = {"sub": uid, "email": email, "email_verified": verified,
                   "given_name": "Asha", "family_name": "Rao"}

        def complete_login(adapter, request, app, token, **kwargs):
            return adapter.get_provider().sociallogin_from_response(request, profile)

        with (
            mock.patch.object(OAuth2Client, "get_access_token",
                              return_value={"access_token": "x"}),
            mock.patch.object(GoogleOAuth2Adapter, "complete_login", complete_login),
        ):
            return self.client.get(reverse("google_callback"),
                                   {"code": "c", "state": state})

    def assertLoggedInAs(self, user):
        self.assertEqual(self.client.session.get("_auth_user_id"), str(user.pk))

    def test_new_student_gets_an_account_without_extra_form(self):
        r = self.google_login("21cs042@klu.ac.in")
        self.assertRedirects(r, reverse("store:home"))
        self.assertLoggedInAs(User.objects.get(email="21cs042@klu.ac.in"))

    def test_existing_account_with_same_email_is_linked(self):
        user = make_user("asha", email="asha@klu.ac.in")
        r = self.google_login("Asha@klu.ac.in")
        self.assertRedirects(r, reverse("store:home"))
        self.assertLoggedInAs(user)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(SocialAccount.objects.get().user, user)
        self.client.logout()
        self.google_login("asha@klu.ac.in")
        self.assertLoggedInAs(user)

    def test_linking_removes_password_set_before_verification(self):
        self.client.post(reverse("accounts:register"), {
            "full_name": "Squatter", "email": "victim@klu.ac.in",
            "password1": PASSWORD, "password2": PASSWORD,
        })
        user = User.objects.get()
        self.assertTrue(user.has_usable_password())
        self.client.logout()
        self.google_login("victim@klu.ac.in")
        user.refresh_from_db()
        self.assertFalse(user.has_usable_password())

    def test_linking_keeps_the_password_of_other_accounts(self):
        old = make_user("old", email="old@klu.ac.in", verified=False)  # no profile row
        proven = make_user("proven", email="proven@klu.ac.in")
        staff = make_user("boss", email="boss@klu.ac.in", verified=False, is_staff=True)
        for n, user in enumerate([old, proven, staff]):
            with self.subTest(user.username):
                self.google_login(user.email, uid=f"g-{n}")
                self.assertLoggedInAs(user)
                user.refresh_from_db()
                self.assertTrue(user.check_password(PASSWORD))
                self.client.logout()

    def test_google_login_verifies_new_and_existing_accounts(self):
        self.google_login("new@klu.ac.in", uid="g-1")
        self.assertTrue(is_verified_student(User.objects.get(email="new@klu.ac.in")))
        self.client.logout()
        user = make_user(email="old@klu.ac.in", verified=False)
        self.google_login("old@klu.ac.in", uid="g-2")
        self.assertTrue(is_verified_student(User.objects.get(pk=user.pk)))

    def test_login_finds_the_account_that_verified_this_college_email(self):
        user = make_user(email="asha@personal.example", verified=False)
        mark_verified(user, "asha@klu.ac.in")
        self.google_login("asha@klu.ac.in")
        self.assertLoggedInAs(user)
        self.assertEqual(User.objects.count(), 1)
        user.refresh_from_db()
        self.assertTrue(user.check_password(PASSWORD))
        self.client.logout()
        self.google_login("asha@klu.ac.in")  # again, now that it is linked
        self.assertLoggedInAs(user)

    def test_logged_in_user_can_verify_with_google(self):
        user = make_user(email="asha@personal.example", verified=False)
        self.client.force_login(user)
        r = self.google_login("asha@klu.ac.in",
                              start="?process=connect&next=/auth/verify/")
        self.assertRedirects(r, reverse("accounts:verify"))
        user = User.objects.get(pk=user.pk)
        self.assertEqual(user.student_profile.college_email, "asha@klu.ac.in")
        self.assertTrue(is_verified_student(user))
        self.assertEqual(user.email, "asha@personal.example")

    def test_no_message_shows_the_username(self):
        self.google_login("21cs042@klu.ac.in")
        r = self.client.get("/")
        self.assertContains(r, "Asha R.")
        self.assertNotContains(r, User.objects.get().username)

    def test_refused_logins_do_not_touch_the_existing_account(self):
        for email, verified in (("asha@klu.ac.in", False), ("asha@gmail.com", True)):
            with self.subTest(email=email, verified=verified):
                user = make_user(email=email)
                r = self.google_login(email, verified=verified)
                self.assertRedirects(r, reverse("accounts:login"))
                self.assertNotIn("_auth_user_id", self.client.session)
                self.assertFalse(SocialAccount.objects.exists())
                user.refresh_from_db()
                self.assertTrue(user.check_password(PASSWORD))

    def test_site_is_not_called_example_com(self):
        self.assertEqual(Site.objects.get_current().name, "CampusMart")
