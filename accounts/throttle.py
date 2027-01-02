"""Limits counted in the database, so they hold across server processes."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import Attempt


class Throttle:
    def __init__(self, action, limit, window):
        self.action, self.limit, self.window = action, limit, window

    def _attempts(self, key):
        # Hashed: failed logins must not build up a list of addresses.
        digest = salted_hmac("accounts.throttle", str(key).lower(),
                             algorithm="sha256").hexdigest()
        return Attempt.objects.filter(action=self.action, key=digest), digest

    def blocked(self, key):
        attempts, _ = self._attempts(key)
        return attempts.filter(
            created__gt=timezone.now() - self.window
        ).count() >= self.limit

    def hit(self, key):
        _, digest = self._attempts(key)
        Attempt.objects.filter(
            action=self.action, created__lte=timezone.now() - self.window
        ).delete()
        Attempt.objects.create(action=self.action, key=digest)

    def clear(self, key):
        self._attempts(key)[0].delete()


LOGIN_WINDOW = timedelta(minutes=10)
login_by_email = Throttle("login-email", 5, LOGIN_WINDOW)
# Higher, because everyone on the campus Wi-Fi may share one address.
login_by_ip = Throttle("login-ip", 50, LOGIN_WINDOW)
like_toggle = Throttle("like", 30, timedelta(minutes=1))
verification_mail = Throttle("verify-mail", 3, timedelta(hours=1))


def client_ip(request):
    """The visitor's address. Behind our proxy, REMOTE_ADDR is the proxy."""
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for", "")
        # The proxy adds the last entry; earlier ones could be made up.
        address = forwarded.rsplit(",", 1)[-1].strip()
        if address:
            return address
    return request.META.get("REMOTE_ADDR", "")
