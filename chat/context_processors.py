from django.utils.functional import SimpleLazyObject

from .models import Message


def chat(request):
    def count():
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return 0
        return Message.objects.unread_for(user).count()

    return {"chat_unread": SimpleLazyObject(count)}  # queried only when rendered
