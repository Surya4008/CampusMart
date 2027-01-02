"""College e-mail domain gate.

Patterns come from settings.GOOGLE_ALLOWED_DOMAINS (who may use Google sign-in)
or settings.ALLOWED_COLLEGE_DOMAINS (sign-up and verification):
  "klu.ac.in"  -> exactly klu.ac.in
  "*.ac.in"    -> any subdomain of ac.in (klu.ac.in, cse.klu.ac.in, ...)
An empty list allows nobody: the gate fails closed.
"""

from django.conf import settings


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
