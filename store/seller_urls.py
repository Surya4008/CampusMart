"""Seller routes. ORDER MATTERS: the old "<username>/" route must stay last,
otherwise "/seller/orders/" would be treated as a user named "orders"."""

from django.urls import path

from . import seller_views, views

app_name = "seller"

urlpatterns = [
    path("", seller_views.dashboard, name="dashboard"),
    path("orders/", seller_views.seller_orders, name="orders"),
    path("products/new/", seller_views.product_create, name="product_create"),
    path("products/<int:pk>/edit/", seller_views.product_edit, name="product_edit"),
    path(
        "products/<int:pk>/delete/", seller_views.product_delete,
        name="product_delete",
    ),
    path("u/<int:user_id>/", views.seller_profile, name="profile"),
    # Links shared before addresses stopped containing usernames. Keep last.
    path("<str:username>/", views.old_seller_profile, name="old_profile"),
]
