"""Who may chat with whom, sending, and e-mail notifications."""

from datetime import timedelta

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from orders.models import OrderItem
from store.models import Product

from .models import Conversation, Message, thread_url

MAX_PER_MINUTE = 20


class ChatError(Exception):
    pass


def can_chat(user, other):
    """Anyone can write to a seller; a seller can write to their buyers.

    Either side can always reply once a conversation exists.
    """
    if user.pk == other.pk or not other.is_active:
        return False
    return (
        Product.objects.public().filter(seller=other).exists()
        or Conversation.objects.between(user, other).exists()
        or OrderItem.objects.filter(
            Q(seller=other, order__user=user) | Q(seller=user, order__user=other)
        ).exists()
    )


def product_for_chat(product_id, user, other):
    """The product being discussed, or None if it isn't one of these two's."""
    if not str(product_id or "").isdecimal():
        return None
    product = Product.objects.filter(
        pk=product_id, seller__in=[user, other]
    ).first()
    return product if product and product.visible_to(user) else None


def send_message(request, other, text, product=None):
    user = request.user
    recent = Message.objects.filter(
        sender=user, created__gt=timezone.now() - timedelta(minutes=1)
    ).count()
    if recent >= MAX_PER_MINUTE:
        raise ChatError("You're sending messages too quickly. Wait a minute.")

    with transaction.atomic():
        first, second = sorted((user.pk, other.pk))
        conversation, _ = Conversation.objects.get_or_create(
            user1_id=first, user2_id=second
        )
        # One e-mail per batch of unread messages, not one per message.
        notify = not conversation.messages.unread_for(other).exists()
        message = Message(conversation=conversation, sender=user, product=product)
        message.text = text
        message.save()
        Conversation.objects.filter(pk=conversation.pk).update(updated=message.created)
    if notify and other.email:
        url = request.build_absolute_uri(thread_url(user))
        # The text itself is left out: e-mail isn't encrypted.
        send_mail(
            f"New message from {user.username} on CampusMart",
            f"Hello {other.username},\n\n{user.username} sent you a message on "
            f"CampusMart. Log in to read it and reply:\n\n{url}\n",
            None,
            [other.email],
            fail_silently=True,
        )
    return message


def mark_read(conversation, user):
    conversation.messages.unread_for(user).update(read_at=timezone.now())
