from allauth.core import context
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.helpers import complete_social_login
from allauth.socialaccount.models import SocialAccount, SocialLogin
from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, TestCase, override_settings

from accounts.adapters import CollegeSocialAccountAdapter
from accounts.domain_gate import (domain_matches, email_domain, is_allowed_email,
                                  username_from_email)
from store.tests.factories import make_user

from .test_auth import GOOGLE_PROVIDERS

User = get_user_model()


class DomainMatchingTests(TestCase):
    def test_exact_match(self):
        self.assertTrue(is_allowed_email("21cs042@klu.ac.in", ["klu.ac.in"]))

    def test_exact_does_not_match_other_domain(self):
        self.assertFalse(is_allowed_email("bob@gmail.com", ["klu.ac.in"]))

    def test_exact_does_not_match_subdomain(self):
        self.assertFalse(is_allowed_email("a@cse.klu.ac.in", ["klu.ac.in"]))

    def test_wildcard_matches_subdomains(self):
        self.assertTrue(is_allowed_email("a@klu.ac.in", ["*.ac.in"]))
        self.assertTrue(is_allowed_email("a@cse.klu.ac.in", ["*.ac.in"]))

    def test_wildcard_does_not_match_bare_domain(self):
        self.assertFalse(is_allowed_email("a@ac.in", ["*.ac.in"]))

    def test_lookalike_domain_rejected(self):
        self.assertFalse(is_allowed_email("a@evilac.in", ["*.ac.in"]))
        self.assertFalse(is_allowed_email("a@klu.ac.in.evil.com", ["klu.ac.in"]))

    def test_case_insensitive(self):
        self.assertTrue(is_allowed_email("A@KLU.AC.IN", ["Klu.Ac.In"]))

    def test_fails_closed_without_patterns(self):
        self.assertFalse(is_allowed_email("a@klu.ac.in", []))
        self.assertFalse(is_allowed_email("a@klu.ac.in", ["", "  "]))

    @override_settings(GOOGLE_ALLOWED_DOMAINS=[])
    def test_fails_closed_from_settings(self):
        self.assertFalse(is_allowed_email("a@klu.ac.in"))

    @override_settings(GOOGLE_ALLOWED_DOMAINS=["klu.ac.in", "*.edu"])
    def test_multiple_patterns_from_settings(self):
        self.assertTrue(is_allowed_email("a@mit.edu"))
        self.assertTrue(is_allowed_email("a@klu.ac.in"))
        self.assertFalse(is_allowed_email("a@gmail.com"))

    def test_invalid_email(self):
        self.assertFalse(is_allowed_email("not-an-email", ["klu.ac.in"]))
        self.assertEqual(email_domain(""), "")
        self.assertFalse(domain_matches("", "klu.ac.in"))

    def test_username_from_email(self):
        self.assertEqual(username_from_email("21CS042@klu.ac.in"), "21cs042")

    def test_username_from_email_is_unique(self):
        make_user("21cs042")
        self.assertEqual(username_from_email("21cs042@klu.ac.in"), "21cs0422")


def build_sociallogin(email, verified=True, uid="1234567890"):
    user = User(email=email, first_name="Kavya", last_name="R")
    account = SocialAccount(
        provider="google",
        uid=uid,
        extra_data={"email": email, "email_verified": verified,
                    "given_name": "Kavya", "family_name": "R"},
    )
    return SocialLogin(
        user=user,
        account=account,
        email_addresses=[EmailAddress(email=email, verified=verified, primary=True)],
    )


def build_request():
    request = RequestFactory().get("/accounts/google/login/callback/")
    SessionMiddleware(lambda r: None).process_request(request)
    request.session.save()
    request._messages = FallbackStorage(request)
    from django.contrib.auth.models import AnonymousUser
    request.user = AnonymousUser()
    return request


@override_settings(GOOGLE_ALLOWED_DOMAINS=["klu.ac.in"],
                   SOCIALACCOUNT_PROVIDERS=GOOGLE_PROVIDERS)
class AdapterTests(TestCase):
    def setUp(self):
        self.adapter = CollegeSocialAccountAdapter()
        self.request = build_request()

    def test_open_for_signup_allowed_domain(self):
        self.assertTrue(self.adapter.is_open_for_signup(
            self.request, build_sociallogin("kavya@klu.ac.in")))

    def test_closed_for_signup_other_domain(self):
        self.assertFalse(self.adapter.is_open_for_signup(
            self.request, build_sociallogin("kavya@gmail.com")))

    def test_pre_social_login_blocks_other_domain(self):
        with self.assertRaises(ImmediateHttpResponse) as ctx:
            self.adapter.pre_social_login(self.request,
                                          build_sociallogin("kavya@gmail.com"))
        self.assertEqual(ctx.exception.response.status_code, 302)
        self.assertEqual(ctx.exception.response["Location"], "/auth/login/")

    def test_pre_social_login_blocks_unverified_email(self):
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(
                self.request, build_sociallogin("kavya@klu.ac.in", verified=False))

    def test_pre_social_login_allows_college_domain(self):
        self.adapter.pre_social_login(self.request,
                                      build_sociallogin("kavya@klu.ac.in"))

    @override_settings(GOOGLE_ALLOWED_DOMAINS=[])
    def test_pre_social_login_fails_closed(self):
        with self.assertRaises(ImmediateHttpResponse):
            self.adapter.pre_social_login(self.request,
                                          build_sociallogin("kavya@klu.ac.in"))

    def test_populate_user_derives_username(self):
        sl = build_sociallogin("21CS099@klu.ac.in")
        user = self.adapter.populate_user(self.request, sl,
                                          {"email": "21CS099@klu.ac.in"})
        self.assertEqual(user.username, "21cs099")


@override_settings(GOOGLE_ALLOWED_DOMAINS=["*.ac.in"],
                   SOCIALACCOUNT_PROVIDERS=GOOGLE_PROVIDERS)
class GoogleLoginFlowTests(TestCase):
    """Run allauth's real completion flow with a prepared SocialLogin."""

    def complete(self, email, **kwargs):
        request = build_request()
        sl = build_sociallogin(email, **kwargs)
        adapter = CollegeSocialAccountAdapter(request)
        adapter.populate_user(request, sl, {"email": email})
        sl.state = {"process": "login"}
        with context.request_context(request):
            sl.provider = sl.account.get_provider(request)
            try:
                return complete_social_login(request, sl)
            except ImmediateHttpResponse as exc:
                return exc.response

    def test_college_account_signs_up_with_derived_username(self):
        response = self.complete("21it007@klu.ac.in")
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="21it007@klu.ac.in")
        self.assertEqual(user.username, "21it007")
        self.assertFalse(user.has_usable_password())
        self.assertTrue(SocialAccount.objects.filter(user=user).exists())

    def test_personal_gmail_is_refused(self):
        response = self.complete("someone@gmail.com")
        self.assertEqual(response["Location"], "/auth/login/")
        self.assertFalse(User.objects.filter(email="someone@gmail.com").exists())

    def test_returning_user_blocked_if_domain_removed(self):
        self.complete("21it007@klu.ac.in", uid="777")
        with override_settings(GOOGLE_ALLOWED_DOMAINS=[]):
            response = self.complete("21it007@klu.ac.in", uid="777")
        self.assertEqual(response["Location"], "/auth/login/")
