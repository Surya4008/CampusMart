"""Accounts by e-mail, hidden usernames and college verification."""

from datetime import timedelta
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.contrib.auth import authenticate, get_user_model
from django.core import mail
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts import throttle
from accounts.models import Attempt, StudentProfile
from accounts.students import (
    display_name,
    generate_username,
    is_verified_student,
    mark_verified,
)
from accounts.verification import tokens
from chat.models import Message
from orders.models import Order
from orders.tests.test_checkout import SHIPPING
from store.models import Product
from store.tests.factories import PASSWORD, make_listing, make_user

User = get_user_model()
LOGIN = reverse("accounts:login")
REGISTER = reverse("accounts:register")
VERIFY = reverse("accounts:verify")


def sign_up_data(**changes):
    return {"full_name": "Priya Devi Sharma", "email": "priya@klu.ac.in",
            "password1": PASSWORD, "password2": PASSWORD, **changes}


class EmailLoginTests(TestCase):
    def setUp(self):
        self.user = make_user("asha", email="Asha.Rao@klu.ac.in")

    def log_in(self, email, password=PASSWORD, **extra):
        return self.client.post(LOGIN, {"username": email, "password": password}, **extra)

    def errors(self, response):
        return response.context["form"].non_field_errors()

    def test_any_letter_case_works(self):
        for email in ("Asha.Rao@klu.ac.in", "asha.rao@KLU.ac.in", " ASHA.RAO@KLU.AC.IN "):
            with self.subTest(email):
                self.assertRedirects(self.log_in(email), reverse("store:home"))
                self.client.logout()

    def test_username_is_not_accepted_on_the_site(self):
        r = self.log_in("asha")
        self.assertIn("username", r.context["form"].errors)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_same_message_for_unknown_email_wrong_password_and_inactive(self):
        make_user(email="gone@klu.ac.in", is_active=False)
        wrong = self.errors(self.log_in(self.user.email, "wrong-pass"))
        self.assertTrue(wrong)
        self.assertEqual(wrong, self.errors(self.log_in("nobody@klu.ac.in")))
        self.assertEqual(wrong, self.errors(self.log_in("gone@klu.ac.in")))

    def test_admin_login_by_username_or_email(self):
        make_user("boss", email="", verified=False, is_staff=True, is_superuser=True)
        make_user("second", email="second@klu.ac.in", is_staff=True, is_superuser=True)
        for name in ("boss", "Second@klu.ac.in"):
            with self.subTest(name):
                r = self.client.post("/admin/login/?next=/admin/",
                                     {"username": name, "password": PASSWORD})
                self.assertRedirects(r, "/admin/")
                self.client.logout()

    def test_blank_email_never_matches(self):
        make_user("boss", email="", verified=False)
        self.assertIsNone(authenticate(username="", password=PASSWORD))
        self.assertIsNone(authenticate(username="@", password=PASSWORD))

    def test_email_is_blocked_after_five_failures(self):
        for n in range(5):
            self.log_in(self.user.email.swapcase(), "wrong", REMOTE_ADDR=f"10.0.0.{n}")
        r = self.log_in(self.user.email, REMOTE_ADDR="10.0.0.99")
        self.assertIn("wait 10 minutes", str(self.errors(r)))
        self.assertNotIn("_auth_user_id", self.client.session)
        other = make_user(email="other@klu.ac.in")
        self.assertEqual(self.log_in(other.email, REMOTE_ADDR="10.0.0.99").status_code, 302)

    def test_unknown_email_is_blocked_the_same_way(self):
        for n in range(5):
            self.log_in("nobody@klu.ac.in", "x", REMOTE_ADDR=f"10.0.0.{n}")
        r = self.log_in("nobody@klu.ac.in", "x", REMOTE_ADDR="10.0.0.99")
        self.assertIn("wait 10 minutes", str(self.errors(r)))

    def test_ip_is_blocked_after_fifty_failures(self):
        for _ in range(49):
            throttle.login_by_ip.hit("127.0.0.1")
        self.assertEqual(self.log_in(self.user.email).status_code, 302)
        self.client.logout()
        self.log_in("nobody@klu.ac.in", "x")
        self.assertIn("wait 10 minutes", str(self.errors(self.log_in(self.user.email))))
        self.assertEqual(
            self.log_in(self.user.email, REMOTE_ADDR="10.9.9.9").status_code, 302)

    def test_block_ends_after_ten_minutes(self):
        for _ in range(5):
            self.log_in(self.user.email, "wrong")
        Attempt.objects.update(created=timezone.now() - timedelta(minutes=10, seconds=1))
        self.assertEqual(self.log_in(self.user.email).status_code, 302)

    def test_success_resets_the_count_for_that_email(self):
        for _ in range(2):
            for n in range(4):
                self.log_in(self.user.email, "wrong", REMOTE_ADDR=f"10.0.0.{n}")
            r = self.log_in(self.user.email, REMOTE_ADDR="10.0.0.9")
            self.assertEqual(r.status_code, 302)
            self.client.logout()

    def test_attempts_do_not_store_the_email(self):
        self.log_in(self.user.email, "wrong")
        self.assertNotIn("asha", str(list(Attempt.objects.values())).lower())

    def test_client_ip_trusts_only_the_proxy_entry(self):
        request = self.client.get(LOGIN).wsgi_request
        request.META["HTTP_X_FORWARDED_FOR"] = "1.1.1.1, 2.2.2.2"
        self.assertEqual(throttle.client_ip(request), "127.0.0.1")
        with override_settings(TRUST_PROXY_HEADERS=True):
            self.assertEqual(throttle.client_ip(request), "2.2.2.2")


class SignUpTests(TestCase):
    def test_asks_only_for_name_email_and_password(self):
        r = self.client.get(REGISTER)
        self.assertEqual(list(r.context["form"].fields),
                         ["full_name", "email", "password1", "password2"])
        self.assertNotContains(r, "sername")

    def test_account_gets_name_and_hidden_random_username(self):
        self.client.post(REGISTER, sign_up_data(email=" Priya@KLU.ac.in "))
        user = User.objects.get()
        self.assertEqual((user.first_name, user.last_name, user.email),
                         ("Priya", "Devi Sharma", "Priya@klu.ac.in"))
        self.assertRegex(user.username, r"^u[a-z0-9]{15}$")
        self.assertEqual(display_name(user), "Priya D.")

    def test_personal_and_lookalike_emails_are_refused(self):
        for email in ("p@gmail.com", "p@klu.ac.in.evil.com", "p@notklu.ac.in"):
            with self.subTest(email):
                r = self.client.post(REGISTER, sign_up_data(email=email))
                self.assertIn("email", r.context["form"].errors)
        self.assertFalse(User.objects.exists())

    def test_duplicate_email_in_other_case_is_refused(self):
        make_user(email="priya@klu.ac.in")
        r = self.client.post(REGISTER, sign_up_data(email="PRIYA@klu.ac.in"))
        self.assertIn("email", r.context["form"].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_email_verified_by_another_account_is_refused(self):
        mark_verified(make_user(email="me@personal.example", verified=False),
                      "priya@klu.ac.in")
        r = self.client.post(REGISTER, sign_up_data())
        self.assertIn("email", r.context["form"].errors)

    def test_simultaneous_sign_up_shows_an_error(self):
        with mock.patch("accounts.views.RegisterForm.save", side_effect=IntegrityError):
            r = self.client.post(REGISTER, sign_up_data())
        self.assertIn("already exists", str(r.context["form"].errors))

    def test_database_refuses_duplicates_but_allows_blank(self):
        make_user(email="a@klu.ac.in")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("x", "A@klu.ac.in", "x")
        User.objects.create_user("y", "", "x")
        User.objects.create_user("z", "", "x")

    def test_email_is_not_accepted_as_a_name(self):
        r = self.client.post(REGISTER, sign_up_data(full_name="me@klu.ac.in"))
        self.assertIn("full_name", r.context["form"].errors)

    def test_generated_usernames_are_unique(self):
        self.assertEqual(len({generate_username() for _ in range(50)}), 50)
        taken = "u" + "a" * 15
        make_user(taken)
        letters = iter("a" * 15 + "b" * 15)
        with mock.patch("accounts.students.secrets.choice", lambda _: next(letters)):
            self.assertEqual(generate_username(), "u" + "b" * 15)


class VerificationTests(TestCase):
    def setUp(self):
        self.user = make_user(email="asha@klu.ac.in", verified=False, first_name="Asha")
        self.client.force_login(self.user)

    def request_link(self, email="asha@klu.ac.in"):
        return self.client.post(VERIFY, {"college_email": email}, follow=True)

    def link(self):
        return next(line for line in mail.outbox[-1].body.splitlines()
                    if line.startswith("http"))

    def verified(self):
        return is_verified_student(User.objects.get(pk=self.user.pk))

    def test_sign_up_sends_a_link_that_verifies(self):
        self.client.logout()
        r = self.client.post(REGISTER, sign_up_data(), follow=True)
        self.assertContains(r, "We sent a link to priya@klu.ac.in")
        self.assertEqual(mail.outbox[0].to, ["priya@klu.ac.in"])
        user = User.objects.get(email="priya@klu.ac.in")
        self.assertNotIn(user.username, mail.outbox[0].body)
        self.assertContains(self.client.get(self.link()), "Verify priya@klu.ac.in?")
        self.assertFalse(is_verified_student(user))  # opening alone isn't enough
        self.client.post(self.link())
        user = User.objects.get(pk=user.pk)
        self.assertTrue(is_verified_student(user))
        self.assertFalse(user.student_profile.signup_unconfirmed)

    def test_link_works_once(self):
        self.request_link()
        self.client.post(self.link())
        self.assertTrue(self.verified())
        self.assertContains(self.client.get(self.link()), "This link doesn't work")

    def test_link_expires_after_24_hours(self):
        self.request_link()
        now = tokens._now()
        with mock.patch.object(tokens, "_now", return_value=now + timedelta(hours=25)):
            r = self.client.post(self.link())
        self.assertContains(r, "This link doesn't work")
        self.assertFalse(self.verified())
        with mock.patch.object(tokens, "_now", return_value=now + timedelta(hours=23)):
            self.client.post(self.link())
        self.assertTrue(self.verified())

    def test_link_only_works_for_the_account_that_asked(self):
        self.request_link()
        link = self.link()
        self.client.logout()
        self.assertEqual(self.client.post(link).status_code, 302)  # to log in
        self.client.force_login(make_user(email="x@klu.ac.in", verified=False))
        self.client.post(link)
        self.assertFalse(StudentProfile.objects.filter(verified_at__isnull=False).exists())

    def test_new_address_cancels_the_earlier_link(self):
        self.request_link()
        first = self.link()
        self.request_link("asha2@klu.ac.in")
        self.client.post(first)
        self.assertFalse(self.verified())

    def test_other_domains_are_refused(self):
        for email in ("a@gmail.com", "a@klu.ac.in.evil.com", "a@evilklu.ac.in"):
            with self.subTest(email):
                self.assertIn("college_email", self.request_link(email).context["form"].errors)
        self.assertEqual(mail.outbox, [])

    @override_settings(ALLOWED_COLLEGE_DOMAINS=["other.edu"])
    def test_domains_come_from_settings(self):
        self.request_link("a@klu.ac.in")
        self.assertEqual(mail.outbox, [])
        self.request_link("a@other.edu")
        self.assertEqual(len(mail.outbox), 1)

    def test_college_email_belongs_to_one_account(self):
        self.request_link()
        other = make_user(email="other@personal.example", verified=False)
        self.assertTrue(mark_verified(other, "ASHA@klu.ac.in"))
        self.client.post(self.link())  # sent before the other account verified it
        self.assertFalse(self.verified())
        self.assertIn("college_email", self.request_link().context["form"].errors)

    def test_three_emails_per_hour(self):
        for _ in range(4):
            r = self.request_link()
        self.assertContains(r, "3 verification emails per hour")
        self.assertEqual(len(mail.outbox), 3)
        Attempt.objects.update(created=timezone.now() - timedelta(minutes=61))
        self.request_link()
        self.assertEqual(len(mail.outbox), 4)

    @override_settings(EMAIL_ENABLED=False)
    def test_page_is_honest_when_email_is_not_set_up(self):
        self.assertContains(self.client.get(VERIFY), "can't send email yet")
        self.request_link()
        self.assertEqual(mail.outbox, [])


class BlockedUntilVerifiedTests(TestCase):
    def setUp(self):
        self.user = make_user(verified=False)
        self.listing = make_listing(make_user("seller"), name="Lamp")
        self.client.force_login(self.user)

    def fill_cart(self):
        self.client.post(reverse("cart:add", args=[self.listing.pk]), {"quantity": 1})

    def test_browsing_and_cart_still_work(self):
        for url in ("/", "/shop/", "/search/?q=lamp", self.listing.get_absolute_url()):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.fill_cart()
        self.assertContains(self.client.get(reverse("cart:detail")), "Lamp")

    def test_checkout_is_blocked(self):
        self.fill_cart()
        url = reverse("orders:checkout")
        self.assertRedirects(self.client.get(url), VERIFY)
        self.assertRedirects(self.client.post(url, SHIPPING), VERIFY)
        self.assertFalse(Order.objects.exists())

    def test_listing_and_editing_are_blocked(self):
        own = make_listing(self.user)
        for url in (reverse("seller:product_create"),
                    reverse("seller:product_edit", args=[own.pk])):
            self.assertRedirects(self.client.get(url), VERIFY)
            self.assertRedirects(self.client.post(url, {"name": "x"}), VERIFY)
        self.assertEqual(Product.objects.count(), 2)

    def test_chat_is_blocked(self):
        url = reverse("chat:thread", args=[self.listing.seller_id])
        self.assertNotContains(self.client.get(url), 'id="chat-form"')
        r = self.client.post(url, {"text": "Hi"},
                             headers={"x-requested-with": "XMLHttpRequest"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Message.objects.exists())

    def test_banner_only_for_unverified(self):
        self.assertContains(self.client.get("/"), "verify-banner")
        mark_verified(self.user, self.user.email)
        self.assertNotContains(self.client.get("/"), "verify-banner")
        self.client.logout()
        self.assertNotContains(self.client.get("/"), "verify-banner")

    def test_staff_are_never_blocked(self):
        self.client.force_login(make_user(verified=False, is_staff=True))
        self.assertNotContains(self.client.get("/"), "verify-banner")
        self.assertEqual(self.client.get(reverse("seller:product_create")).status_code, 200)


class NamesTests(TestCase):
    def test_display_name(self):
        for first, last, shown in (("Priya", "sharma", "Priya S."), ("Priya", "", "Priya"),
                                   ("", "Sharma", "Student"), ("a@klu.ac.in", "", "Student")):
            self.assertEqual(display_name(User(first_name=first, last_name=last)), shown)

    def test_no_page_or_email_shows_a_username_or_another_email(self):
        seller = make_user("sellerlogin", email="s.private@klu.ac.in",
                           first_name="Meera", last_name="Nair")
        buyer = make_user("buyerlogin", email="b.private@klu.ac.in",
                          first_name="Ravi", last_name="Teja")
        lamp = make_listing(seller, name="Lamp", stock=5)
        self.client.force_login(buyer)
        self.client.post(reverse("chat:thread", args=[seller.pk]),
                         {"text": "Hi", "product": lamp.pk})
        self.client.post(reverse("cart:add", args=[lamp.pk]), {"quantity": 1})
        self.client.post(reverse("orders:checkout"), SHIPPING)
        order = Order.objects.get()
        shared = ["/", "/shop/", "/search/?q=lamp", lamp.get_absolute_url(),
                  reverse("seller:profile", args=[seller.pk]), reverse("chat:inbox")]
        visits = [
            (buyer, seller, [*shared, reverse("chat:thread", args=[seller.pk]),
                             "/orders/", order.get_absolute_url(), VERIFY]),
            (seller, buyer, [*shared, reverse("chat:unread"), "/seller/",
                             "/seller/orders/", reverse("chat:thread", args=[buyer.pk])]),
        ]
        for viewer, other, urls in visits:
            self.client.force_login(viewer)
            for url in urls:
                with self.subTest(url, viewer=viewer.username):
                    r = self.client.get(url)
                    self.assertEqual(r.status_code, 200)
                    for hidden in ("sellerlogin", "buyerlogin", other.email):
                        self.assertNotContains(r, hidden)
        sent = "".join(m.subject + m.body for m in mail.outbox)
        self.assertIn("Ravi T.", sent)
        for hidden in ("sellerlogin", "buyerlogin", buyer.email):
            self.assertNotIn(hidden, sent)

    def test_badge_only_for_verified_sellers(self):
        make_listing(make_user(first_name="Meera"), name="Lamp")
        self.assertContains(self.client.get("/shop/"), "Verified student")
        StudentProfile.objects.all().delete()
        self.assertNotContains(self.client.get("/shop/"), "Verified student")

    def test_badges_need_no_query_per_product(self):
        def queries():
            with CaptureQueriesContext(connection) as captured:
                self.client.get("/shop/")
            return len(captured)
        make_listing(make_user())
        self.client.get("/shop/")  # the first visit also creates a session
        one = queries()
        for _ in range(4):
            make_listing(make_user())
        self.assertEqual(queries(), one)

    def test_old_links_with_usernames_redirect(self):
        seller = make_user("oldname")
        make_listing(seller)
        self.assertRedirects(self.client.get("/seller/oldname/"),
                             reverse("seller:profile", args=[seller.pk]))
        self.client.force_login(make_user())
        self.assertRedirects(self.client.get("/messages/with/oldname/"),
                             reverse("chat:thread", args=[seller.pk]))


class PasswordResetPrivacyTests(TestCase):
    def test_same_answer_any_case_and_no_username(self):
        user = make_user("hiddenlogin", email="asha@klu.ac.in")
        url = reverse("accounts:password_reset")
        known = self.client.post(url, {"email": "ASHA@klu.ac.in"}, follow=True)
        unknown = self.client.post(url, {"email": "ghost@klu.ac.in"}, follow=True)
        text = "we have sent a reset link"
        self.assertContains(known, text)
        self.assertContains(unknown, text)
        self.assertEqual([m.to for m in mail.outbox], [[user.email]])
        self.assertNotIn("hiddenlogin", mail.outbox[0].body + mail.outbox[0].subject)


class MigrationHelperTests(TestCase):
    def test_duplicates_stop_the_migration_and_are_listed_by_id(self):
        migration = import_module("accounts.migrations.0003_unique_email")
        migration.check_duplicates(apps, None)
        with mock.patch.object(User._default_manager.__class__, "exclude") as exclude:
            rows = exclude.return_value.annotate.return_value.values.return_value
            rows.annotate.return_value.filter.return_value = [{"lower": "a@klu.ac.in"}]
            user = make_user(email="a@klu.ac.in", verified=False)
            with self.assertRaisesMessage(RuntimeError, f"[[{user.pk}]]"):
                migration.check_duplicates(apps, None)

    def test_google_accounts_become_verified(self):
        from allauth.socialaccount.models import SocialAccount

        good, unproven = make_user(verified=False), make_user(verified=False)
        for user, email, proven in ((good, "g@klu.ac.in", True), (unproven, "u@klu.ac.in", False)):
            SocialAccount.objects.create(user=user, provider="google", uid=email,
                                         extra_data={"email": email, "email_verified": proven})
        import_module("accounts.migrations.0002_existing_accounts").forwards(apps, None)
        self.assertEqual(StudentProfile.objects.get().user, good)
