"""Who may chat with whom, sending, and e-mail notifications."""

from datetime import timedelta

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.utils import timezone

from accounts.students import can_trade, display_name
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
    if not can_trade(user):
        raise ChatError("Verify your college email to send messages.")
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
            f"New message from {display_name(user)} on CampusMart",
            f"Hello {other.first_name or 'there'},\n\n{display_name(user)} sent you a message on "
            f"CampusMart. Log in to read it and reply:\n\n{url}\n",
            None,
            [other.email],
            fail_silently=True,
        )
    return message


def mark_read(conversation, user, up_to=None):
    """Mark what `user` received as read, optionally only up to a message id."""
    messages = conversation.messages.unread_for(user)
    if up_to is not None:
        messages = messages.filter(pk__lte=up_to)
    messages.update(read_at=timezone.now())


def conversation_rows(user):
    """The user's conversations, newest first, with what a list needs to show."""
    newest = Message.objects.filter(conversation=OuterRef("pk")).order_by("-pk")
    conversations = list(
        Conversation.objects.for_user(user)
        .select_related("user1", "user2")
        .annotate(
            last_id=Subquery(newest.values("pk")[:1]),
            product_id=Subquery(
                newest.filter(product__isnull=False).values("product")[:1]
            ),
            unread=Count(
                "messages",
                filter=Q(messages__read_at__isnull=True) & ~Q(messages__sender=user),
            ),
        )
    )
    last = Message.objects.in_bulk([c.last_id for c in conversations if c.last_id])
    products = Product.objects.in_bulk(
        [c.product_id for c in conversations if c.product_id]
    )
    rows = []
    for c in conversations:
        product = products.get(c.product_id)
        rows.append({
            "other": c.other(user),
            "url": thread_url(c.other(user)),
            "last": last.get(c.last_id),
            "product": product if product and product.visible_to(user) else None,
            "unread": c.unread,
        })
    return rows
