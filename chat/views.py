from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, OuterRef, Q, Subquery
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .forms import MessageForm
from .models import Conversation, Message, thread_url
from .services import ChatError, can_chat, mark_read, product_for_chat, send_message

THREAD_SIZE = 100


def _partner(request, username):
    other = get_object_or_404(get_user_model(), username=username)
    if not can_chat(request.user, other):
        raise Http404("No such conversation")
    return other


def _as_json(message, user):
    product = message.product
    linked = product and product.visible_to(user)
    return {
        "id": message.pk,
        "mine": message.sender_id == user.pk,
        "text": message.text,
        "time": timezone.localtime(message.created).strftime("%d %b, %H:%M"),
        "product": product.name if linked else "",
        "product_url": product.get_absolute_url() if linked else "",
    }


@never_cache
@login_required
def inbox(request):
    user = request.user
    latest = Message.objects.filter(conversation=OuterRef("pk")).order_by("-pk")
    conversations = list(
        Conversation.objects.for_user(user)
        .select_related("user1", "user2")
        .annotate(
            last_id=Subquery(latest.values("pk")[:1]),
            unread=Count(
                "messages",
                filter=Q(messages__read_at__isnull=True) & ~Q(messages__sender=user),
            ),
        )
    )
    last = Message.objects.in_bulk([c.last_id for c in conversations if c.last_id])
    rows = [
        {"other": c.other(user), "url": thread_url(c.other(user)),
         "last": last.get(c.last_id), "unread": c.unread}
        for c in conversations
    ]
    return render(request, "chat/inbox.html", {"rows": rows})


@never_cache
@login_required
def thread(request, username):
    user = request.user
    other = _partner(request, username)
    wants_json = request.headers.get("x-requested-with") == "XMLHttpRequest"

    if request.method == "POST":
        form = MessageForm(request.POST)
        error = None
        if form.is_valid():
            product = product_for_chat(request.POST.get("product"), user, other)
            try:
                send_message(request, other, form.cleaned_data["text"], product)
            except ChatError as exc:
                error = str(exc)
        else:
            error = form.errors["text"][0]
        if wants_json:
            return JsonResponse({"ok": not error, "error": error},
                                status=400 if error else 200)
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


@never_cache
@login_required
@require_GET
def updates(request, username):
    """Messages newer than ?after=<id>, polled by the open chat page."""
    other = _partner(request, username)
    after = request.GET.get("after", "")
    conversation = Conversation.objects.between(request.user, other).first()
    if conversation is None:
        return JsonResponse({"messages": []})
    new = list(
        conversation.messages.select_related("product")
        .filter(pk__gt=int(after) if after.isdecimal() else 0)[:THREAD_SIZE]
    )
    # Mark only what is being returned, so nothing is read before it's shown.
    conversation.messages.unread_for(request.user).filter(
        pk__in=[m.pk for m in new]
    ).update(read_at=timezone.now())
    return JsonResponse({"messages": [_as_json(m, request.user) for m in new]})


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
            "sender": latest.sender.username,
            "url": thread_url(latest.sender),
        },
    })
