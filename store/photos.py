"""Turns an uploaded photo into the one format the site keeps."""

from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, WebPImagePlugin

PHOTO_SIZE = (1000, 1000)
MAX_PHOTOS = 5
# Vercel refuses requests over 4.5 MB. static/js/photo-picker.js shrinks photos
# in the browser, so that five of them fit.
MAX_PHOTO_BYTES = 4 * 1024 * 1024
FORMATS = ("JPEG", "PNG", WebPImagePlugin.WebPImageFile.format, "GIF")


class ProcessedPhoto(ContentFile):
    """A square JPEG made by process_photo, which needs no more work."""


def process_photo(file):
    """Return `file` as an upright, centred 1000x1000 JPEG without metadata."""
    if isinstance(file, ProcessedPhoto):
        return file
    if file.size > MAX_PHOTO_BYTES:
        raise ValidationError("Choose a photo smaller than 4 MB.")
    try:
        file.seek(0)
        with Image.open(file, formats=FORMATS) as img:
            img.draft("RGB", PHOTO_SIZE)  # big JPEGs are decoded at a smaller size
            img = ImageOps.exif_transpose(img)
            img = ImageOps.fit(img.convert("RGBA"), PHOTO_SIZE)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError(
            "This file isn't a photo we can read. Use a JPEG, PNG or WebP photo."
        ) from None
    # Drawing on a new image leaves EXIF, GPS, XMP and comments behind.
    square = Image.new("RGB", PHOTO_SIZE, "white")
    square.paste(img, mask=img.getchannel("A"))
    out = BytesIO()
    square.save(out, format="JPEG", quality=82, optimize=True)
    return ProcessedPhoto(out.getvalue(), name="photo.jpg")
