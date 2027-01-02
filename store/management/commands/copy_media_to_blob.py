"""Copy local product photos to Vercel Blob, keeping their names."""

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.management.base import BaseCommand, CommandError

from store.models import Product, ProductImage
from store.storage import VercelBlobStorage


class Command(BaseCommand):
    help = "Copy the photos used by products from MEDIA_ROOT to Vercel Blob."

    def handle(self, *args, **options):
        if not settings.BLOB_READ_WRITE_TOKEN:
            raise CommandError("Set BLOB_READ_WRITE_TOKEN first.")
        local = FileSystemStorage()
        remote = VercelBlobStorage()
        copied = skipped = 0
        missing = []
        names = {
            name for model in (Product, ProductImage)
            for name in model.objects.exclude(image="").values_list("image", flat=True)
        }
        for name in sorted(names):
            if not local.exists(name):
                missing.append(name)
            elif remote.exists(name):
                skipped += 1
            else:
                with local.open(name) as photo:
                    remote.save(name, photo)
                copied += 1
        self.stdout.write(f"{copied} copied, {skipped} already there.")
        if missing:
            raise CommandError("Not found in MEDIA_ROOT: " + ", ".join(missing))
