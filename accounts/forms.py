from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)

from .domain_gate import is_allowed_email

User = get_user_model()


class BootstrapMixin:
    def _style(self):
        for field in self.fields.values():
            css = "form-check-input" if isinstance(
                field.widget, forms.CheckboxInput
            ) else "form-control"
            field.widget.attrs.setdefault("class", css)


class RegisterForm(BootstrapMixin, UserCreationForm):
    email = forms.EmailField(required=True, help_text="Your college e-mail address.")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "first_name", "last_name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        domains = settings.REGISTRATION_ALLOWED_DOMAINS
        if not is_allowed_email(email, domains):
            raise forms.ValidationError(
                f"Use your college e-mail address ({', '.join(domains)})."
            )
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this e-mail already exists.")
        return email


class LoginForm(BootstrapMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()


class ResetRequestForm(BootstrapMixin, PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def save(self, *args, request=None, **kwargs):
        # Link to the host being visited, not the django.contrib.sites record
        # (which is "example.com" by default). ALLOWED_HOSTS validates the host.
        if request is not None:
            kwargs["domain_override"] = request.get_host()
        return super().save(*args, request=request, **kwargs)


class ResetPasswordForm(BootstrapMixin, SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
