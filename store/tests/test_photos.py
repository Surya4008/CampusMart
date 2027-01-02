"""Photo processing, several photos per listing, the migration and the gallery."""

from io import BytesIO
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from PIL import Image

from store.models import Product, ProductImage
from store.photos import process_photo

from .factories import (
    image_file, make_admin, make_category, make_listing, make_product, make_user,
)
from .test_seller import listing_data

RED, GREEN, BLUE = (200, 30, 30), (30, 160, 30), (30, 30, 200)
NOT_A_PHOTO = "This file isn&#x27;t a photo we can read"


def text_file(name="photo.jpg"):
    return SimpleUploadedFile(name, b"<script>alert(1)</script>", "image/jpeg")


def near(pixel, colour):
    return all(abs(a - b) < 12 for a, b in zip(pixel, colour))


def opened(file):
    file.seek(0)
    return Image.open(BytesIO(file.read()))


class ProcessPhotoTests(SimpleTestCase):
    def test_every_shape_and_format_becomes_a_square_jpeg(self):
        for size, mode, fmt in [((1600, 900), "RGB", "JPEG"), ((90, 400), "RGB", "WEBP"),
                                ((300, 200), "RGBA", "PNG"), ((40, 40), "L", "GIF"),
                                ((300, 200), "CMYK", "JPEG")]:
            with self.subTest(size=size, fmt=fmt):
                colour = {"L": 9, "CMYK": (1, 2, 3, 4)}.get(mode, RED)
                img = opened(process_photo(image_file(size, mode, fmt, colour=colour)))
                self.assertEqual((img.format, img.mode, img.size),
                                 ("JPEG", "RGB", (1000, 1000)))

    def test_phone_photo_holding_several_pictures(self):
        buf = BytesIO()
        Image.new("RGB", (400, 300), RED).save(
            buf, "MPO", save_all=True, append_images=[Image.new("RGB", (400, 300), BLUE)])
        file = SimpleUploadedFile("phone.jpg", buf.getvalue())
        self.assertEqual(opened(file).format, "MPO")
        self.assertTrue(near(opened(process_photo(file)).getpixel((500, 500)), RED))

    def test_crops_around_the_centre(self):
        wide = Image.new("RGB", (900, 300), RED)
        wide.paste(GREEN, (300, 0, 600, 300))
        buf = BytesIO()
        wide.save(buf, "PNG")
        img = opened(process_photo(SimpleUploadedFile("w.png", buf.getvalue())))
        for spot in [(10, 10), (500, 500), (990, 990)]:
            self.assertTrue(near(img.getpixel(spot), GREEN), spot)

    def test_transparent_parts_become_white(self):
        buf = BytesIO()
        Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(buf, "PNG")
        img = opened(process_photo(SimpleUploadedFile("c.png", buf.getvalue())))
        self.assertTrue(near(img.getpixel((500, 500)), (255, 255, 255)))

    def test_location_and_other_metadata_are_removed(self):
        exif = Image.Exif()
        exif[0x010F] = "SecretPhone"
        exif.get_ifd(0x8825).update({1: "N", 2: (16.0, 26.0, 30.0), 3: "E",
                                     4: (80.0, 37.0, 12.0)})
        upload = image_file(fmt="JPEG", exif=exif, comment=b"SecretComment",
                            xmp=b"<x>SecretXmp</x>")
        original = opened(upload)
        self.assertTrue(original.getexif().get_ifd(0x8825))  # the test photo has GPS
        upload.seek(0)
        raw = upload.read()
        for secret in (b"SecretPhone", b"SecretComment", b"SecretXmp"):
            self.assertIn(secret, raw)
        result = process_photo(upload)
        img = opened(result)
        self.assertEqual(dict(img.getexif()), {})
        self.assertEqual(dict(img.getexif().get_ifd(0x8825)), {})
        self.assertFalse(img.info.keys() & {"exif", "xmp", "comment"})
        result.seek(0)
        self.assertNotIn(b"Secret", result.read())

    def test_sideways_phone_photo_is_turned_upright(self):
        # Stored on its side: what should be the top half is the left half.
        stored = Image.new("RGB", (800, 800), BLUE)
        stored.paste(RED, (0, 0, 400, 800))
        exif = Image.Exif()
        exif[0x0112] = 6  # "turn 90 degrees clockwise to view"
        buf = BytesIO()
        stored.save(buf, "JPEG", exif=exif)
        img = opened(process_photo(SimpleUploadedFile("p.jpg", buf.getvalue())))
        self.assertTrue(near(img.getpixel((500, 100)), RED))
        self.assertTrue(near(img.getpixel((500, 900)), BLUE))

    def test_refuses_files_that_are_not_photos(self):
        cut_off = image_file(fmt="JPEG").read()[:900]
        for file in (text_file(), SimpleUploadedFile("x.jpg", cut_off),
                     image_file(fmt="TIFF")):
            with self.assertRaisesMessage(ValidationError, "isn't a photo we can read"):
                process_photo(file)

    def test_refuses_huge_dimensions(self):
        with mock.patch("PIL.Image.MAX_IMAGE_PIXELS", 1000):
            with self.assertRaises(ValidationError):
                process_photo(image_file())


class ListingPhotosTests(TestCase):
    def setUp(self):
        self.seller = make_user()
        self.client.force_login(self.seller)
        self.cat = make_category()
        self.new_url = reverse("seller:product_create")

    def create(self, *files, **extra):
        return self.client.post(
            self.new_url, listing_data(self.cat, photos=list(files), **extra))

    def listing(self, *colours):
        self.create(*[image_file(colour=c) for c in colours])
        product = Product.objects.latest("pk")
        self.assertEqual(self.colours(product), list(colours))
        return product

    def edit(self, product, files=(), **extra):
        return self.client.post(
            reverse("seller:product_edit", args=[product.pk]),
            listing_data(self.cat, photos=list(files), **extra))

    def colours(self, product):
        """The photos in order, recognised by colour; also checks the cover."""
        product.refresh_from_db()
        photos = list(product.photos.all())
        self.assertEqual(product.image.name, photos[0].image.name)
        self.assertEqual([p.order for p in photos], list(range(len(photos))))
        found = []
        for photo in photos:
            with Image.open(photo.image.path) as img:
                self.assertEqual(img.size, (1000, 1000))
                found += [c for c in (RED, GREEN, BLUE) if near(img.getpixel((5, 5)), c)]
        return found

    def test_one_to_five_photos(self):
        for count in (1, 5):
            r = self.create(*[image_file() for _ in range(count)])
            self.assertRedirects(r, reverse("seller:dashboard"))
            self.assertEqual(Product.objects.latest("pk").photos.count(), count)

    def test_no_photo_is_refused(self):
        self.assertContains(self.create(), "Add at least one photo.")
        self.assertFalse(Product.objects.exists())

    def test_six_photos_are_refused(self):
        r = self.create(*[image_file() for _ in range(6)])
        self.assertContains(r, "Add up to 5 photos.")
        self.assertFalse(Product.objects.exists())

    def test_one_bad_file_refuses_the_listing(self):
        r = self.create(image_file(), text_file())
        self.assertContains(r, NOT_A_PHOTO)
        self.assertContains(r, "choose them again")
        self.assertFalse(Product.objects.exists())

    def test_photos_too_large_together_are_refused(self):
        size = image_file().size
        with mock.patch("store.forms.MAX_PHOTO_BYTES", size + 1):
            self.assertContains(self.create(image_file(), image_file()),
                                "over 4 MB together")
        self.assertFalse(Product.objects.exists())

    def test_cover_is_the_first_photo(self):
        product = self.listing(GREEN, RED)
        Product.objects.update(status="approved")
        self.assertContains(self.client.get(reverse("store:shop")), product.image.url)

    def test_new_photos_can_be_put_in_another_order(self):
        self.create(image_file(colour=RED), image_file(colour=GREEN),
                    **{"position-new-0": "2", "position-new-1": "1"})
        self.assertEqual(self.colours(Product.objects.get()), [GREEN, RED])

    def test_edit_keeps_photos_when_nothing_is_chosen(self):
        product = self.listing(RED, GREEN)
        names = [p.image.name for p in product.photos.all()]
        self.assertRedirects(self.edit(product), reverse("seller:dashboard"))
        self.assertEqual([p.image.name for p in product.photos.all()], names)

    def test_edit_adds_removes_and_reorders_together(self):
        product = self.listing(RED, GREEN)
        red, green = product.photos.all()
        self.edit(product, [image_file(colour=BLUE)], remove=[red.pk], **{
            f"position-{green.pk}": "2", "position-new-0": "1"})
        self.assertEqual(self.colours(product), [BLUE, GREEN])
        self.assertEqual(product.status, Product.Status.PENDING)

    def test_typing_one_number_is_enough_without_javascript(self):
        for moved, to, expected in [(2, 1, [BLUE, RED, GREEN]), (0, 3, [GREEN, BLUE, RED])]:
            product = self.listing(RED, GREEN, BLUE)
            data = {f"position-{p.pk}": n for n, p in enumerate(product.photos.all(), 1)}
            data[list(data)[moved]] = to
            self.edit(product, **data)
            self.assertEqual(self.colours(product), expected)

    def test_removing_every_photo_or_passing_five_is_refused(self):
        product = self.listing(RED, GREEN)
        ids = [p.pk for p in product.photos.all()]
        self.assertContains(self.edit(product, remove=ids), "Add at least one photo.")
        r = self.edit(product, [image_file() for _ in range(4)])
        self.assertContains(r, "can have up to 5 photos")
        self.assertEqual(self.colours(product), [RED, GREEN])

    def test_other_products_photos_cannot_be_touched(self):
        theirs = make_listing(make_user(), image=image_file(colour=BLUE))
        photo = theirs.photos.get()
        product = self.listing(RED)
        self.edit(product, remove=[photo.pk], **{f"position-{photo.pk}": "1"})
        self.assertEqual(self.colours(product), [RED])
        self.assertEqual(self.colours(theirs), [BLUE])

    def test_failed_upload_changes_nothing(self):
        product = self.listing(RED)
        with mock.patch("django.core.files.storage.FileSystemStorage._save",
                        side_effect=OSError("storage is down")):
            with self.assertRaises(OSError):
                self.edit(product, [image_file(colour=BLUE)], name="Renamed")
        self.assertEqual(self.colours(product), [RED])
        self.assertEqual(product.name, "Used Drafter")

    def test_form_works_without_javascript(self):
        product = self.listing(RED, GREEN)
        r = self.client.get(reverse("seller:product_edit", args=[product.pk]))
        for photo in product.photos.all():
            self.assertContains(r, f'name="position-{photo.pk}"')
            self.assertContains(r, f'name="remove" value="{photo.pk}"')
        self.assertContains(r, 'type="file" name="photos"')
        self.assertContains(r, " multiple")

    def test_listing_saved_by_the_previous_version_keeps_its_photo(self):
        """Its cover was stored after the migration, so it has no ProductImage."""
        product = self.listing(RED)
        ProductImage.objects.all().delete()
        self.assertContains(self.client.get(product.get_absolute_url()),
                            product.image.url)
        self.edit(product, [image_file(colour=GREEN)])
        self.assertEqual(self.colours(product), [RED, GREEN])


class GalleryTests(TestCase):
    def test_main_photo_and_thumbnail_links(self):
        product = make_product(image=image_file())
        product.photos.create(image=image_file(), order=1)
        r = self.client.get(product.get_absolute_url())
        for n, photo in enumerate(product.photos.all(), 1):
            self.assertContains(r, f'id="photo-{n}"')
            self.assertContains(r, f'href="#photo-{n}"')
            self.assertContains(r, photo.image.url)

    def test_single_photo_has_no_thumbnails_and_none_shows_a_placeholder(self):
        r = self.client.get(make_product(image=image_file()).get_absolute_url())
        self.assertContains(r, "data-gallery")
        self.assertNotContains(r, "data-thumbs")
        r = self.client.get(make_product().get_absolute_url())
        self.assertNotContains(r, "data-gallery")
        self.assertContains(r, "bi-image")


class AdminPhotoTests(TestCase):
    def setUp(self):
        self.client.force_login(make_admin())
        self.data = {
            "category": make_category().pk, "name": "Lamp", "slug": "lamp",
            "condition": "new", "price": "10", "stock": "1", "status": "approved",
            "available": "on", "photos-TOTAL_FORMS": "2", "photos-INITIAL_FORMS": "0",
            "photos-0-order": "1", "photos-1-order": "0",
        }
        self.url = reverse("admin:store_product_add")

    def test_add_product_with_photos(self):
        r = self.client.post(self.url, {
            **self.data, "photos-0-image": image_file(colour=RED),
            "photos-1-image": image_file(colour=BLUE)})
        self.assertEqual(r.status_code, 302)
        product = Product.objects.get()
        self.assertEqual(product.photos.count(), 2)
        with Image.open(product.image.path) as img:
            self.assertEqual(img.size, (1000, 1000))
            self.assertTrue(near(img.getpixel((5, 5)), BLUE))
        r = self.client.get(reverse("admin:store_product_change", args=[product.pk]))
        self.assertContains(r, product.image.url)

    def test_photo_rules_apply(self):
        for files in ({}, {"photos-0-image": text_file()}):
            r = self.client.post(self.url, {**self.data, **files})
            self.assertEqual(r.status_code, 200)
        self.assertContains(r, NOT_A_PHOTO)
        many = {f"photos-{i}-{k}": v for i in range(6)
                for k, v in (("image", image_file()), ("order", i))}
        r = self.client.post(self.url, {**self.data, **many, "photos-TOTAL_FORMS": "6"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Product.objects.exists())

    def test_product_that_never_had_a_photo_can_still_be_edited(self):
        product = make_product("Old", category=make_category())
        r = self.client.post(
            reverse("admin:store_product_change", args=[product.pk]),
            {**self.data, "name": "Newer", "photos-TOTAL_FORMS": "0"})
        self.assertEqual(r.status_code, 302)
        product.refresh_from_db()
        self.assertEqual(product.name, "Newer")


class PhotoMigrationTests(TransactionTestCase):
    def migrate(self, name):
        target = [("store", name)]
        MigrationExecutor(connection).migrate(target)
        return MigrationExecutor(connection).loader.project_state(target).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_existing_photos_are_kept_without_new_files(self):
        apps = self.migrate("0007_remove_product_posted_on")
        OldProduct = apps.get_model("store", "Product")
        cat = apps.get_model("store", "Category").objects.create(name="C", slug="c")
        for slug, image in (("with", "products/2026/12/lamp.jpg"), ("without", "")):
            OldProduct.objects.create(name=slug, slug=slug, category=cat, price=5,
                                      condition="good", image=image)
        before = list(OldProduct.objects.order_by("pk").values())
        with mock.patch("django.core.files.storage.Storage.save",
                        side_effect=AssertionError("must not upload again")):
            apps = self.migrate("0009_existing_photos")
        NewProduct = apps.get_model("store", "Product")
        self.assertEqual(list(NewProduct.objects.order_by("pk").values()), before)
        photo = apps.get_model("store", "ProductImage").objects.get()
        self.assertEqual((photo.product.slug, photo.image.name, photo.order),
                         ("with", "products/2026/12/lamp.jpg", 0))
        # Going back keeps every product and its cover too.
        apps = self.migrate("0007_remove_product_posted_on")
        self.assertEqual(
            list(apps.get_model("store", "Product").objects.order_by("pk").values()),
            before)
