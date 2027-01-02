from django.conf import settings
from django.utils.functional import SimpleLazyObject

from .models import Category, Product


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "CAMPUS_ADDRESS": settings.CAMPUS_ADDRESS,
        "GOOGLE_LOGIN_ENABLED": settings.GOOGLE_LOGIN_ENABLED,
        # Lazy: only queried when the navbar and footer are rendered.
        "nav_categories": SimpleLazyObject(Category.objects.tree),
        "footer_trending": Product.objects.featured()[:8],
    }
