"""The floating chat button and the JSON it uses."""

from unittest import mock

from django.test import Client
from django.urls import reverse

from chat.models import Message
from store.tests.factories import image_file, make_product, make_user

from .test_chat import ChatTestCase, thread

LIST = reverse("chat:conversations")
AJAX = {"x-requested-with": "XMLHttpRequest"}


def updates(user):
    return reverse("chat:updates", args=[user.pk])


def read(user):
    return reverse("chat:read", args=[user.pk])


class ButtonTests(ChatTestCase):
    def test_visitors_get_the_button_but_nothing_private(self):
        self.send(self.buyer, self.seller, "private words")
        self.client.logout()
        r = self.client.get("/shop/")
        self.assertContains(r, 'id="chat-fab"')
        self.assertContains(r, "Log in or sign up to message")
        self.assertContains(r, "/auth/login/?next=/shop/")
        for hidden in ("chat-badge", "data-user", "data-conversations-url",
                       "data-thread-url", "data-chat-unread-url",
                       "chat-thread-template", "private words"):
            self.assertNotContains(r, hidden)

    def test_login_link_on_the_login_page_has_no_next(self):
        self.assertNotContains(self.client.get("/auth/login/"), "?next=")

    def test_members_get_a_badge_with_their_own_count(self):
        self.send(self.buyer, self.seller)
        r = self.client.get("/")  # as the buyer
        self.assertContains(r, 'chat-badge d-none">0</span>')
        self.client.force_login(self.seller)
        r = self.client.get("/")
        self.assertContains(r, 'chat-badge">1</span>')
        self.assertContains(r, reverse("chat:unread"))
        self.assertNotContains(r, "Log in or sign up to message")

    def test_not_on_the_messages_pages_or_in_the_navbar(self):
        self.client.force_login(self.buyer)
        r = self.client.get(reverse("chat:inbox"))
        self.assertNotContains(r, 'id="chat-fab"')
        nav = self.client.get("/").content.decode().split("</nav>")[0]
        self.assertNotIn("Messages", nav)

    def test_chat_with_seller_opens_the_panel_on_that_product(self):
        r = self.client.get(self.product.get_absolute_url())
        self.assertContains(
            r, f'data-chat-user="{self.seller.pk}" data-chat-product="{self.product.pk}"')


class EndpointTests(ChatTestCase):
    def test_anonymous_users_are_sent_to_login(self):
        for url in (LIST, updates(self.seller), reverse("chat:unread")):
            self.assertRedirects(self.client.get(url), f"/auth/login/?next={url}")
        for url in (read(self.seller), thread(self.seller)):
            r = self.client.post(url, {"text": "x", "up_to": "1"}, headers=AJAX)
            self.assertRedirects(r, f"/auth/login/?next={url}")

    def test_non_participants_get_404(self):
        self.send(self.buyer, self.seller, "private words")
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(updates(self.buyer)).status_code, 404)
        self.assertEqual(
            self.client.post(read(self.buyer), {"up_to": "9"}).status_code, 404)
        r = self.client.post(thread(self.buyer), {"text": "Hi"}, headers=AJAX)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client.get(LIST).json(), {"conversations": []})

    def test_changes_need_a_csrf_token_and_a_post(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.buyer)
        for url in (thread(self.seller), read(self.seller)):
            r = strict.post(url, {"text": "Hi", "up_to": "1"}, headers=AJAX)
            self.assertEqual(r.status_code, 403)
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(read(self.seller)).status_code, 405)
        self.assertFalse(Message.objects.exists())

    def test_list_shows_product_name_photo_and_unread(self):
        lamp = make_product("Photo Lamp", seller=self.seller, status="approved",
                            image=image_file())
        self.seller.first_name, self.seller.last_name = "Meera", "Nair"
        self.seller.save()
        self.send(self.buyer, self.seller, "first", product=lamp.pk)
        self.send(self.buyer, self.seller, "second")
        row = self.client.get(LIST).json()["conversations"][0]
        self.assertEqual(
            (row["user_id"], row["name"], row["product"], row["photo"], row["last"],
             row["mine"], row["unread"]),
            (self.seller.pk, "Meera N.", "Photo Lamp", lamp.image.url, "second", True, 0))
        self.client.force_login(self.seller)
        row = self.client.get(LIST).json()["conversations"][0]
        self.assertEqual((row["mine"], row["unread"]), (False, 2))

    def test_list_hides_a_product_that_is_no_longer_public(self):
        self.send(self.buyer, self.seller, product=self.product.pk)
        type(self.product).objects.update(available=False)
        row = self.client.get(LIST).json()["conversations"][0]
        self.assertEqual((row["product"], row["photo"]), ("", ""))

    def test_list_needs_no_query_per_conversation(self):
        self.send(self.buyer, self.seller, product=self.product.pk)
        self.client.force_login(self.seller)
        with self.assertNumQueries(5):  # session, user, conversations, messages, products
            self.client.get(LIST)
        for _ in range(3):
            self.send(make_user(), self.seller, product=self.product.pk)
        self.client.force_login(self.seller)
        with self.assertNumQueries(5):
            self.client.get(LIST)

    def test_send_returns_the_stored_message(self):
        self.client.force_login(self.buyer)
        r = self.client.post(thread(self.seller), {"text": " Hello "}, headers=AJAX)
        message = Message.objects.get()
        self.assertEqual(message.text, "Hello")
        self.assertEqual(r.json()["message"]["id"], message.pk)
        self.assertTrue(r.json()["message"]["mine"])

    def test_send_refuses_blank_and_too_long(self):
        self.client.force_login(self.buyer)
        for text in ("", "  \n ", "x" * (Message.MAX_LENGTH + 1)):
            r = self.client.post(thread(self.seller), {"text": text}, headers=AJAX)
            self.assertEqual(r.status_code, 400)
            self.assertTrue(r.json()["error"])
        self.assertFalse(Message.objects.exists())

    def test_first_load_has_the_latest_messages_and_the_product(self):
        self.send(self.buyer, self.seller, "one")
        self.send(self.buyer, self.seller, "two")
        data = self.client.get(updates(self.seller), {"product": self.product.pk}).json()
        self.assertEqual([m["text"] for m in data["messages"]], ["one", "two"])
        self.assertEqual(data["product"], {"id": self.product.pk, "name": "Used Lamp"})
        with mock.patch("chat.views.THREAD_SIZE", 1):  # only the newest fit
            data = self.client.get(updates(self.seller)).json()
        self.assertEqual([m["text"] for m in data["messages"]], ["two"])

    def test_mark_read_only_touches_messages_to_me(self):
        self.send(self.buyer, self.seller, "to seller")
        self.send(self.seller, self.buyer, "to buyer")
        self.send(make_user(), self.seller, "someone else")
        newest = Message.objects.latest("pk").pk
        self.client.force_login(self.buyer)
        self.client.post(read(self.seller), {"up_to": newest})
        self.assertEqual(self.unread(self.buyer)["count"], 0)
        self.assertEqual(self.unread(self.seller)["count"], 2)
        self.client.force_login(self.buyer)
        for bad in ("", "abc", "-1"):
            r = self.client.post(read(self.seller), {"up_to": bad})
            self.assertEqual(r.status_code, 400)
