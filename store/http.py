"""Small request helpers shared by the store and the cart."""

from django.utils.http import url_has_allowed_host_and_scheme


def wants_json(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest" or (
        "application/json" in request.headers.get("accept", "")
    )


def safe_next(request):
    """The page to return to, or None if it is missing or on another site."""
    url = request.POST.get("next") or request.GET.get("next")
    if url and url_has_allowed_host_and_scheme(
        url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return url
    return None
