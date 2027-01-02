from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailBackend(ModelBackend):
    """Log in with an e-mail address in any letter case.

    Django's own backend stays enabled after this one, so staff without an
    e-mail can still use their username on the admin login page.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or "@" not in username or password is None:
            return None
        User = get_user_model()
        user = User.objects.filter(email__iexact=username.strip()).first()
        if user is None:
            # Take as long as for a real account, so timing reveals nothing.
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
