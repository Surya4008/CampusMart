"""College e-mail domain gate for Google sign-in.

Patterns come from settings.GOOGLE_ALLOWED_DOMAINS:
  "klu.ac.in"  -> exactly klu.ac.in
  "*.ac.in"    -> any subdomain of ac.in (klu.ac.in, cse.klu.ac.in, ...)
An empty list allows nobody: the gate fails closed.
"""

import re

from django.conf import settings
from django.contrib.auth import get_user_model


def email_domain(email):
    if not email or "@" not in email:
        return ""
    return email.rsplit("@", 1)[1].strip().lower().rstrip(".")


def domain_matches(domain, pattern):
    domain = (domain or "").strip().lower().rstrip(".")
    pattern = (pattern or "").strip().lower().rstrip(".")
    if not domain or not pattern:
        return False
    if pattern.startswith("*."):
        suffix = pattern[1:]  # ".ac.in"
        return domain.endswith(suffix) and len(domain) > len(suffix)
    return domain == pattern


def is_allowed_email(email, patterns=None):
    if patterns is None:
        patterns = getattr(settings, "GOOGLE_ALLOWED_DOMAINS", [])
    patterns = [p for p in (patterns or []) if p and p.strip()]
    if not patterns:
        return False
    domain = email_domain(email)
    return any(domain_matches(domain, p) for p in patterns)


def username_from_email(email):
    """'21CS042@klu.ac.in' -> '21cs042' (unique: adds 2, 3... on clashes)."""
    User = get_user_model()
    local = (email or "").split("@", 1)[0].lower()
    base = re.sub(r"[^\w.+-]", "", local)[:140] or "student"
    candidate = base
    n = 2
    while User.objects.filter(username__iexact=candidate).exists():
        candidate = f"{base}{n}"
        n += 1
    return candidate
