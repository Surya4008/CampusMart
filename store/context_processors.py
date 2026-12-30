from django.conf import settings

from .models import Category, Product


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "CAMPUS_ADDRESS": settings.CAMPUS_ADDRESS,
        "GOOGLE_LOGIN_ENABLED": settings.GOOGLE_LOGIN_ENABLED,
        "nav_categories": Category.objects.filter(is_active=True),
        # Lazy: only queried when the footer is rendered.
        "footer_trending": Product.objects.featured()[:8],
    }
