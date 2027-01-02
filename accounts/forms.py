from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    BaseUserCreationForm,
    PasswordResetForm,
    SetPasswordForm,
)

from .domain_gate import is_allowed_email
from .models import StudentProfile
from .students import generate_username, verified_owner
from .throttle import client_ip, login_by_email, login_by_ip

User = get_user_model()

DUPLICATE_EMAIL = "An account with this email already exists."
EMAIL_TAKEN = "This college email is already verified on another account."


def check_college_domain(email):
    domains = settings.ALLOWED_COLLEGE_DOMAINS
    if not is_allowed_email(email, domains):
        raise forms.ValidationError(
            f"Use your college email address ({', '.join(domains)})."
        )


class BootstrapMixin:
    def _style(self):
        for field in self.fields.values():
            css = "form-check-input" if isinstance(
                field.widget, forms.CheckboxInput
            ) else "form-control"
            field.widget.attrs.setdefault("class", css)


class RegisterForm(BootstrapMixin, BaseUserCreationForm):
    full_name = forms.CharField(
        max_length=150, widget=forms.TextInput(attrs={"autocomplete": "name"}),
        help_text="Others see your first name and last initial, e.g. Priya S.",
    )
    email = forms.EmailField(
        label="Email", widget=forms.EmailInput(attrs={"autocomplete": "email"})
    )

    class Meta:
        model = User
        fields = ("email",)

    field_order = ["full_name", "email", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        domains = ", ".join(settings.ALLOWED_COLLEGE_DOMAINS)
        self.fields["email"].help_text = f"Your college email address ({domains})."
        self._style()

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if "@" in name:
            raise forms.ValidationError("Enter your name, not an email address.")
        # Set here so the password is also checked against the name.
        self.instance.first_name, _, self.instance.last_name = name.partition(" ")
        return name

    def clean_email(self):
        email = self.cleaned_data["email"]
        check_college_domain(email)
        if User.objects.filter(email__iexact=email).exists() or verified_owner(email):
            raise forms.ValidationError(DUPLICATE_EMAIL)
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = generate_username()
        if commit:
            user.save()
            StudentProfile.objects.create(user=user, signup_unconfirmed=True)
        return user


class LoginForm(BootstrapMixin, AuthenticationForm):
    # Django names this field "username"; it holds an e-mail address here.
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Please enter a correct email and password. Note that "
                         "the password is case-sensitive.",
        "blocked": "Too many failed attempts. Please wait 10 minutes and try again.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean(self):
        email = self.cleaned_data.get("username")
        if not email or not self.cleaned_data.get("password"):
            return self.cleaned_data
        ip = client_ip(self.request)
        if login_by_email.blocked(email) or login_by_ip.blocked(ip):
            raise forms.ValidationError(self.error_messages["blocked"], code="blocked")
        try:
            cleaned = super().clean()
        except forms.ValidationError:
            login_by_email.hit(email)
            login_by_ip.hit(ip)
            raise
        login_by_email.clear(email)
        return cleaned


class CollegeEmailForm(BootstrapMixin, forms.Form):
    college_email = forms.EmailField(label="College email")

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self._style()

    def clean_college_email(self):
        email = User.objects.normalize_email(self.cleaned_data["college_email"])
        check_college_domain(email)
        owner = verified_owner(email)
        if owner and owner != self.user:
            raise forms.ValidationError(EMAIL_TAKEN)
        return email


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
