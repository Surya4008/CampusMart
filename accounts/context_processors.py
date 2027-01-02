from .students import can_trade


def student(request):
    user = getattr(request, "user", None)
    needed = bool(user and user.is_authenticated and not can_trade(user))
    return {"needs_verification": needed}
