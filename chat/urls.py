from django.urls import path

from . import views

app_name = "chat"

urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("unread/", views.unread, name="unread"),
    path("conversations/", views.conversations, name="conversations"),
    path("u/<int:user_id>/", views.thread, name="thread"),
    path("u/<int:user_id>/updates/", views.updates, name="updates"),
    path("u/<int:user_id>/read/", views.mark_shown, name="read"),
    # Links in e-mails sent before addresses stopped containing usernames.
    path("with/<str:username>/", views.old_thread),
]
