"""Uploaded photos on Vercel Blob, for hosts without a permanent disk."""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible
from django.utils.encoding import filepath_to_uri
from vercel.blob import BlobNotFoundError
from vercel.blob import sync as blob

TOKEN_PREFIX = "vercel_blob_rw_"


@deconstructible
class VercelBlobStorage(Storage):
    """Files in a public Blob store.

    The Blob package reads BLOB_READ_WRITE_TOKEN from the environment itself;
    here the token only tells us the store's public address.
    """

    @property
    def base_url(self):
        token = settings.BLOB_READ_WRITE_TOKEN
        store_id = token.removeprefix(TOKEN_PREFIX).partition("_")[0]
        if not token.startswith(TOKEN_PREFIX) or not store_id:
            raise ImproperlyConfigured("BLOB_READ_WRITE_TOKEN is not a valid token.")
        return f"https://{store_id.lower()}.public.blob.vercel-storage.com/"

    def url(self, name):
        return self.base_url + filepath_to_uri(name).lstrip("/")

    def exists(self, name):
        try:
            blob.head_blob(name)
        except BlobNotFoundError:
            return False
        return True

    def size(self, name):
        return blob.head_blob(name).size

    def delete(self, name):
        blob.delete_blob(name)

    def _open(self, name, mode="rb"):
        return ContentFile(blob.get_blob(name, access="public").body, name=name)

    def _save(self, name, content):
        content.seek(0)
        blob.put_blob(name, content.read(), access="public")
        return name
