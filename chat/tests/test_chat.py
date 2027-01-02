from cryptography.fernet import Fernet
from django.core import mail
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse

from chat import crypto
from chat.models import Conversation, Message
from chat.services import MAX_PER_MINUTE
from orders.models import Order, OrderItem
from orders.tests.test_checkout import SHIPPING
from store.tests.factories import make_product, make_user


def thread(user):
    return reverse("chat:thread", args=[user.pk])


class ChatTestCase(TestCase):
    def setUp(self):
        self.buyer = make_user("buyer")
        self.seller = make_user("seller")
        self.stranger = make_user("stranger")
        self.product = make_product("Used Lamp", seller=self.seller, status="approved")

    def send(self, sender, to, text="Is it available?", **extra):
        self.client.force_login(sender)
        return self.client.post(thread(to), {"text": text, **extra})

    def unread(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("chat:unread")).json()


class EncryptionTests(ChatTestCase):
    def test_text_is_not_stored_in_plain_form(self):
        self.send(self.buyer, self.seller, "secret meeting place")
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM chat_message")
            row = str(cursor.fetchall())
        self.assertNotIn("secret", row)
        self.assertEqual(Message.objects.get().text, "secret meeting place")

    def test_key_rotation_and_wrong_key(self):
        old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        with override_settings(CHAT_ENCRYPTION_KEYS=[old]):
            token = crypto.encrypt("नमस्ते ₹500")
        with override_settings(CHAT_ENCRYPTION_KEYS=[new, old]):
            self.assertEqual(crypto.decrypt(token), "नमस्ते ₹500")
        with override_settings(CHAT_ENCRYPTION_KEYS=[new]):
            self.assertEqual(crypto.decrypt(token), crypto.UNREADABLE)


class PermissionTests(ChatTestCase):
    def test_login_required(self):
        for url in (thread(self.seller), reverse("chat:inbox"), reverse("chat:unread")):
            self.assertRedirects(self.client.get(url), f"/auth/login/?next={url}")

    def test_only_sellers_can_be_contacted_first(self):
        self.assertEqual(self.send(self.buyer, self.stranger).status_code, 404)
        self.assertEqual(self.send(self.seller, self.buyer).status_code, 404)
        self.assertEqual(self.send(self.seller, self.seller).status_code, 404)
        self.assertFalse(Message.objects.exists())

    def test_seller_can_reply_and_write_to_their_buyer(self):
        self.send(self.buyer, self.seller)
        self.assertRedirects(self.send(self.seller, self.buyer, "Yes"),
                             thread(self.buyer))
        self.assertEqual(Conversation.objects.count(), 1)
        customer = make_user("customer")
        order = Order.objects.create(user=customer, **SHIPPING)
        OrderItem.objects.create(order=order, product=self.product, seller=self.seller,
                                 product_name="Used Lamp", unit_price=1)
        self.assertEqual(self.send(self.seller, customer).status_code, 302)

    def test_others_cannot_see_a_conversation(self):
        self.send(self.buyer, self.seller, "private words")
        self.client.force_login(self.stranger)
        self.assertNotContains(self.client.get(reverse("chat:inbox")), "private words")
        self.assertNotContains(self.client.get(thread(self.seller)), "private words")
        r = self.client.get(reverse("chat:updates", args=[self.seller.pk]))
        self.assertEqual(r.json()["messages"], [])
        self.assertEqual(self.client.get(thread(self.buyer)).status_code, 404)


class MessageTests(ChatTestCase):
    def test_message_shown_with_product_and_escaped(self):
        page = self.product.get_absolute_url()
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(page),
                            f"{thread(self.seller)}?product={self.product.pk}")
        self.send(self.buyer, self.seller, "<script>x</script>", product=self.product.pk)
        self.client.force_login(self.seller)
        r = self.client.get(thread(self.buyer))
        self.assertContains(r, "&lt;script&gt;x&lt;/script&gt;")
        self.assertContains(r, page)

    def test_unrelated_product_is_ignored(self):
        other = make_product("Other", seller=self.stranger, status="approved")
        for bad in (other.pk, "abc", "99999"):
            self.send(self.buyer, self.seller, product=bad)
        self.assertFalse(Message.objects.filter(product__isnull=False).exists())

    def test_blank_long_and_too_many_messages_rejected(self):
        self.send(self.buyer, self.seller, "   ")
        self.send(self.buyer, self.seller, "x" * (Message.MAX_LENGTH + 1))
        self.assertEqual(Message.objects.count(), 0)
        for _ in range(MAX_PER_MINUTE):
            self.send(self.buyer, self.seller)
        r = self.client.post(thread(self.seller), {"text": "one more"},
                             headers={"x-requested-with": "XMLHttpRequest"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("too quickly", r.json()["error"])
        self.assertEqual(Message.objects.count(), MAX_PER_MINUTE)


class NotificationTests(ChatTestCase):
    def test_both_sides_are_notified(self):
        self.send(self.buyer, self.seller)
        self.assertEqual(self.unread(self.buyer), {"count": 0, "latest": None})
        data = self.unread(self.seller)
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["latest"]["url"], thread(self.buyer))
        self.assertContains(self.client.get("/"), 'chat-badge">1</span>')
        self.assertContains(self.client.get(reverse("chat:inbox")), "Is it available?")
        self.client.get(thread(self.buyer))  # opening it marks it read
        self.assertEqual(self.unread(self.seller)["count"], 0)
        self.send(self.seller, self.buyer, "Yes")
        self.assertEqual(self.unread(self.buyer)["count"], 1)

    def test_inbox_counts_only_messages_from_the_other_person(self):
        self.send(self.buyer, self.seller)
        self.send(self.buyer, self.seller)
        r = self.client.get(reverse("chat:inbox"))
        self.assertEqual(r.context["rows"][0]["unread"], 0)
        self.client.force_login(self.seller)
        r = self.client.get(reverse("chat:inbox"))
        self.assertEqual(r.context["rows"][0]["unread"], 2)

    def test_updates_returns_new_messages_and_only_shown_ones_become_read(self):
        self.send(self.buyer, self.seller, "one")
        first = Message.objects.get().pk
        self.send(self.buyer, self.seller, "two")
        self.client.force_login(self.seller)
        url = reverse("chat:updates", args=[self.buyer.pk])
        data = self.client.get(url, {"after": first}).json()
        self.assertEqual([m["text"] for m in data["messages"]], ["two"])
        self.assertFalse(data["messages"][0]["mine"])
        self.assertEqual(self.unread(self.seller)["count"], 2)  # fetching isn't reading
        self.client.post(reverse("chat:read", args=[self.buyer.pk]), {"up_to": first})
        self.assertEqual(self.unread(self.seller)["count"], 1)  # "two" wasn't shown

    def test_one_email_per_unread_batch_without_the_text(self):
        self.send(self.buyer, self.seller, "secret words")
        self.send(self.buyer, self.seller, "more")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.seller.email])
        self.assertNotIn("secret", mail.outbox[0].body)
        self.assertIn("http://testserver" + thread(self.buyer), mail.outbox[0].body)
        self.client.force_login(self.seller)
        self.client.get(thread(self.buyer))
        self.send(self.buyer, self.seller, "again")
        self.assertEqual(len(mail.outbox), 2)
