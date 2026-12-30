from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    # Classic username/password auth.
    path("auth/", include("accounts.urls")),
    # django-allauth (Google OAuth). Callback: /accounts/google/login/callback/
    path("accounts/", include("allauth.urls")),
    path("cart/", include("cart.urls")),
    path("orders/", include("orders.urls")),
    path("messages/", include("chat.urls")),
    path("seller/", include("store.seller_urls")),
    path("", include("store.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
