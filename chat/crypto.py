"""Encryption of chat messages at rest (Fernet: AES-128-CBC + HMAC-SHA256).

settings.CHAT_ENCRYPTION_KEYS lists the keys: the first encrypts, all of them
decrypt, so a key can be rotated by putting the new one in front.
"""

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings

UNREADABLE = "[This message can't be decrypted]"


def _fernet():
    return MultiFernet([Fernet(key) for key in settings.CHAT_ENCRYPTION_KEYS])


def encrypt(text):
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return UNREADABLE
