from allauth.account.signals import user_logged_in
from allauth.socialaccount.signals import social_account_added
from django.contrib.auth import get_user_model
from django.db.models.signals import pre_save
from django.dispatch import receiver

from .adapters import is_college_login, sociallogin_email
from .students import mark_verified


@receiver(pre_save, sender=get_user_model())
def normalise_email(sender, instance, **kwargs):
    instance.email = sender.objects.normalize_email((instance.email or "").strip())


@receiver([user_logged_in, social_account_added])
def google_counts_as_verified(sender, sociallogin=None, **kwargs):
    if sociallogin and is_college_login(sociallogin):
        mark_verified(sociallogin.user, sociallogin_email(sociallogin))
