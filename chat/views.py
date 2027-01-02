from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from accounts.students import display_name

from .forms import MessageForm
from .models import Conversation, Message, thread_url
from .services import (
    ChatError,
    can_chat,
    conversation_rows,
    mark_read,
    product_for_chat,
    send_message,
)

THREAD_SIZE = 100


def _partner(request, **lookup):
    other = get_object_or_404(get_user_model(), **lookup)
    if not can_chat(request.user, other):
        raise Http404("No such conversation")
    return other


def _when(moment):
    return timezone.localtime(moment).strftime("%d %b, %H:%M")


def _as_json(message, user):
    product = message.product
    linked = product and product.visible_to(user)
    return {
        "id": message.pk,
        "mine": message.sender_id == user.pk,
        "text": message.text,
        "time": _when(message.created),
        "product": product.name if linked else "",
        "product_url": product.get_absolute_url() if linked else "",
    }


@never_cache
@login_required
def inbox(request):
    return render(request, "chat/inbox.html", {"rows": conversation_rows(request.user)})


@never_cache
@login_required
@require_GET
def conversations(request):
    """The inbox as JSON, for the chat panel."""
    user = request.user
    return JsonResponse({"conversations": [
        {
            "user_id": row["other"].pk,
            "name": display_name(row["other"]),
            "product": row["product"].name if row["product"] else "",
            "photo": row["product"].image.url
            if row["product"] and row["product"].image else "",
            "last": row["last"].text if row["last"] else "",
            "mine": bool(row["last"] and row["last"].sender_id == user.pk),
            "time": _when(row["last"].created) if row["last"] else "",
            "unread": row["unread"],
        }
        for row in conversation_rows(user)
    ]})


@never_cache
@login_required
def thread(request, user_id):
    user = request.user
    other = _partner(request, pk=user_id)
    wants_json = request.headers.get("x-requested-with") == "XMLHttpRequest"

    if request.method == "POST":
        form = MessageForm(request.POST)
        error = message = None
        if form.is_valid():
            product = product_for_chat(request.POST.get("product"), user, other)
            try:
                message = send_message(request, other, form.cleaned_data["text"], product)
            except ChatError as exc:
                error = str(exc)
        else:
            error = form.errors["text"][0]
        if wants_json:
            if error:
                return JsonResponse({"ok": False, "error": error}, status=400)
            return JsonResponse({"ok": True, "message": _as_json(message, user)})
        if error:
            messages.error(request, error)
        return redirect(thread_url(other))

    conversation = Conversation.objects.between(user, other).first()
    history = []
    if conversation:
        mark_read(conversation, user)
        recent = conversation.messages.select_related("product").order_by("-pk")
        history = [_as_json(m, user) for m in reversed(recent[:THREAD_SIZE])]
    return render(
        request,
        "chat/thread.html",
        {
            "other": other,
            "history": history,
            "last_id": history[-1]["id"] if history else 0,
            "product": product_for_chat(request.GET.get("product"), user, other),
            "max_length": Message.MAX_LENGTH,
        },
    )


@login_required
def old_thread(request, username):
    return redirect(thread_url(_partner(request, username=username)))


@never_cache
@login_required
@require_GET
def updates(request, user_id):
    """Messages newer than ?after=<id>, or the latest ones without it.

    Reading changes nothing; the page reports what it has shown to mark_shown.
    """
    other = _partner(request, pk=user_id)
    after = request.GET.get("after", "")
    after = int(after) if after.isdecimal() else 0
    conversation = Conversation.objects.between(request.user, other).first()
    found = []
    if conversation:
        history = conversation.messages.select_related("product")
        if after:
            found = history.filter(pk__gt=after)[:THREAD_SIZE]
        else:
            found = reversed(history.order_by("-pk")[:THREAD_SIZE])
    product = product_for_chat(request.GET.get("product"), request.user, other)
    return JsonResponse({
        "name": display_name(other),
        "product": product and {"id": product.pk, "name": product.name},
        "messages": [_as_json(m, request.user) for m in found],
    })


@login_required
@require_POST
def mark_shown(request, user_id):
    """Mark received messages up to up_to=<id> as read."""
    other = _partner(request, pk=user_id)
    up_to = request.POST.get("up_to", "")
    if not up_to.isdecimal():
        return JsonResponse({"ok": False}, status=400)
    conversation = Conversation.objects.between(request.user, other).first()
    if conversation:
        mark_read(conversation, request.user, int(up_to))
    return JsonResponse({"ok": True})


@never_cache
@login_required
@require_GET
def unread(request):
    """Unread count and newest unread message, polled from every page."""
    waiting = Message.objects.unread_for(request.user)
    latest = waiting.select_related("sender").order_by("-pk").first()
    return JsonResponse({
        "count": waiting.count(),
        "latest": latest and {
            "id": latest.pk,
            "sender": display_name(latest.sender),
            "user_id": latest.sender_id,
            "url": thread_url(latest.sender),
        },
    })
