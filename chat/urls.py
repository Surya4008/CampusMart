from django.urls import path

from . import views

app_name = "chat"

urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("unread/", views.unread, name="unread"),
    # "with/" keeps usernames such as "unread" from clashing with fixed routes.
    path("with/<str:username>/", views.thread, name="thread"),
    path("with/<str:username>/updates/", views.updates, name="updates"),
]
