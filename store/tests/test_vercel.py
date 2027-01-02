"""Hosting on Vercel: settings, photo storage, upload size."""

import json
import os
import subprocess
import sys
from io import StringIO
from unittest import mock

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from vercel.blob import BlobNotFoundError

from store.models import Product
from store.storage import VercelBlobStorage

from .factories import image_file, make_category, make_product, make_user

TOKEN = "vercel_blob_rw_AbC123_secret"
BASE_URL = "https://abc123.public.blob.vercel-storage.com/"


class FakeBlob:
    """Stands in for the Blob service."""

    def __init__(self):
        self.files = {}

    def put_blob(self, name, body, *, access):
        assert access == "public" and name not in self.files
        self.files[name] = body

    def head_blob(self, name):
        if name not in self.files:
            raise BlobNotFoundError(name)
        return mock.Mock(size=len(self.files[name]))

    def get_blob(self, name, *, access):
        return mock.Mock(body=self.files[name])

    def delete_blob(self, name):
        self.files.pop(name, None)


class VercelSettingsTests(SimpleTestCase):
    """Settings are read once at import, so load them in a new process."""

    ENV = {
        "VERCEL": "1", "DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": "x",
        "CHAT_ENCRYPTION_KEY": "x", "ALLOWED_HOSTS": "shop.example",
        "VERCEL_URL": "one.vercel.app",
        "DATABASE_URL": "postgresql://u:p%40ss@db.example/shop?sslmode=require",
        "BLOB_READ_WRITE_TOKEN": TOKEN,
    }
    CODE = (
        "import json, config.settings as s; d = s.DATABASES['default'];"
        "print(json.dumps([d['ENGINE'], d['PASSWORD'], d['OPTIONS'],"
        "d['DISABLE_SERVER_SIDE_CURSORS'], s.ALLOWED_HOSTS,"
        "s.STORAGES['default']['BACKEND']]))"
    )

    def load(self, **changes):
        return subprocess.run(
            [sys.executable, "-c", self.CODE], cwd=settings.BASE_DIR, text=True,
            capture_output=True, env={**os.environ, **self.ENV, **changes},
        )

    def test_uses_hosted_database_and_blob(self):
        result = self.load()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [
            "django.db.backends.postgresql", "p@ss", {"sslmode": "require"}, True,
            ["shop.example", "one.vercel.app"], "store.storage.VercelBlobStorage",
        ])

    def test_refuses_to_start_without_permanent_storage(self):
        for name in ("DATABASE_URL", "BLOB_READ_WRITE_TOKEN"):
            with self.subTest(name):
                result = self.load(**{name: ""})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"{name} must be set on Vercel", result.stderr)


@override_settings(BLOB_READ_WRITE_TOKEN=TOKEN)
class BlobStorageTests(TestCase):
    def setUp(self):
        self.blob = FakeBlob()
        patcher = mock.patch("store.storage.blob", self.blob)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_open_and_delete(self):
        storage = VercelBlobStorage()
        name = storage.save("products/a b.jpg", ContentFile(b"one"))
        self.assertEqual(storage.url("products/a b.jpg"), BASE_URL + "products/a%20b.jpg")
        self.assertEqual((storage.open(name).read(), storage.size(name)), (b"one", 3))
        # A second file with the same name must not replace the first.
        self.assertNotEqual(storage.save(name, ContentFile(b"two")), name)
        self.assertEqual(self.blob.files[name], b"one")
        storage.delete(name)
        self.assertFalse(storage.exists(name))

    def test_product_photo_is_resized_and_stored(self):
        with mock.patch.object(
            Product._meta.get_field("image"), "storage", VercelBlobStorage()
        ):
            product = make_product(name="Lamp", image=image_file())
            self.assertTrue(product.image.url.startswith(BASE_URL + "products/"))
        self.assertTrue(self.blob.files[product.image.name].startswith(b"\xff\xd8"))

    def test_copy_media_keeps_names_and_can_be_repeated(self):
        product = make_product(image=image_file())
        second = product.photos.create(image=image_file(), order=1)
        out = StringIO()
        call_command("copy_media_to_blob", stdout=out)
        call_command("copy_media_to_blob", stdout=out)
        self.assertEqual(out.getvalue().splitlines(),
                         ["2 copied, 0 already there.", "0 copied, 2 already there."])
        self.assertEqual(set(self.blob.files), {product.image.name, second.image.name})

    def test_copy_media_reports_missing_photos(self):
        product = make_product(image=image_file())
        FileSystemStorage().delete(product.image.name)
        with self.assertRaisesMessage(CommandError, product.image.name):
            call_command("copy_media_to_blob", stdout=StringIO())


class PhotoSizeTests(TestCase):
    def test_oversized_photo_is_refused(self):
        self.client.force_login(make_user())
        data = {
            "category": make_category().pk, "name": "Lamp", "condition": "good",
            "description": "Works", "location": "Hostel B", "actual_price": "10",
            "price": "10", "stock": 1,
        }
        url = reverse("seller:product_create")
        # The review message belongs after submitting, not on the empty form.
        self.assertNotContains(self.client.get(url), "review")
        with mock.patch("store.photos.MAX_PHOTO_BYTES", 100):
            response = self.client.post(url, {**data, "photos": image_file()})
        self.assertContains(response, "Choose a photo smaller than 4 MB.")
        self.assertFalse(Product.objects.exists())
        response = self.client.post(url, {**data, "photos": image_file()}, follow=True)
        self.assertContains(response, "An admin will review it")
        self.assertTrue(Product.objects.get().image)
