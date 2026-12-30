from django import forms

from .models import Message


class MessageForm(forms.Form):
    text = forms.CharField(
        max_length=Message.MAX_LENGTH,
        error_messages={"required": "Write a message first."},
    )
