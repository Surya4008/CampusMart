from django.urls import path

from . import views

app_name = "store"

urlpatterns = [
    path("", views.home, name="home"),
    path("search/", views.search, name="search"),
    path("liked/", views.liked, name="liked"),
    path("shop/", views.shop, name="shop"),
    path("about/", views.about, name="about"),
    path("services/", views.services, name="services"),
    path("contact/", views.contact, name="contact"),
    path("faq/", views.faq, name="faq"),
    path("terms/", views.terms, name="terms"),
    path("privacy/", views.privacy, name="privacy"),
    path("category/<slug:slug>/", views.category_detail, name="category"),
    path("product/<int:pk>/like/", views.like, name="like"),
    path("product/<slug:slug>/report/", views.report_product, name="report"),
    path("product/<slug:slug>/", views.product_detail, name="product"),
]
