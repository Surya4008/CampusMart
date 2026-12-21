from django.conf import settings

from .models import Category


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "CAMPUS_ADDRESS": settings.CAMPUS_ADDRESS,
        "GOOGLE_LOGIN_ENABLED": settings.GOOGLE_LOGIN_ENABLED,
        "nav_categories": Category.objects.all(),
    }
