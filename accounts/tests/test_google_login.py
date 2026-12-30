from unittest import mock
from urllib.parse import parse_qs, urlparse

from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.views import GoogleOAuth2Adapter
from allauth.socialaccount.providers.oauth2.client import OAuth2Client
from django.contrib.auth import get_user_model
from django.contrib.sites.models import Site
from django.test import TestCase, override_settings
from django.urls import reverse

from store.tests.factories import PASSWORD, make_user

from .test_auth import GOOGLE_PROVIDERS

User = get_user_model()


@override_settings(GOOGLE_LOGIN_ENABLED=True, GOOGLE_ALLOWED_DOMAINS=["klu.ac.in"],
                   SOCIALACCOUNT_PROVIDERS=GOOGLE_PROVIDERS)
class GoogleLoginTests(TestCase):
    def google_login(self, email, verified=True, uid="g-1"):
        """Run the real redirect and callback; only Google's replies are faked."""
        r = self.client.post("/accounts/google/login/")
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
        self.assertLoggedInAs(User.objects.get(username="21cs042"))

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
        user = make_user("squatter", email="victim@klu.ac.in")
        self.google_login("victim@klu.ac.in")
        user.refresh_from_db()
        self.assertFalse(user.has_usable_password())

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
