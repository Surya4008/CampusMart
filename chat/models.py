"""One private conversation per pair of users; message text is encrypted."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from . import crypto


class ConversationQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(Q(user1=user) | Q(user2=user))

    def between(self, a, b):
        first, second = sorted((a.pk, b.pk))
        return self.filter(user1_id=first, user2_id=second)


class Conversation(models.Model):
    # user1 always has the smaller id, so each pair has exactly one row.
    user1 = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="+", on_delete=models.CASCADE
    )
    user2 = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="+", on_delete=models.CASCADE
    )
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(default=timezone.now, db_index=True)

    objects = ConversationQuerySet.as_manager()

    class Meta:
        ordering = ["-updated"]
        constraints = [
            models.UniqueConstraint(fields=["user1", "user2"], name="chat_one_per_pair")
        ]

    def __str__(self):
        return f"Conversation #{self.pk}"

    def other(self, user):
        return self.user2 if self.user1_id == user.pk else self.user1


class MessageQuerySet(models.QuerySet):
    def unread_for(self, user):
        return self.filter(
            Q(conversation__user1=user) | Q(conversation__user2=user),
            read_at__isnull=True,
        ).exclude(sender=user)


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation, related_name="messages", on_delete=models.CASCADE
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="+", on_delete=models.CASCADE
    )
    # The product being asked about, if the chat was opened from its page.
    product = models.ForeignKey(
        "store.Product", related_name="+", on_delete=models.SET_NULL,
        null=True, blank=True,
    )
    ciphertext = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    objects = MessageQuerySet.as_manager()

    MAX_LENGTH = 2000

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return f"Message #{self.pk}"  # never the text

    @property
    def text(self):
        return crypto.decrypt(self.ciphertext)

    @text.setter
    def text(self, value):
        self.ciphertext = crypto.encrypt(value)


def thread_url(user):
    return reverse("chat:thread", args=[user.username])
