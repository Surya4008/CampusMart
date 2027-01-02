"""Tiny helpers for building test data (no external factory library)."""

import itertools
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from accounts.students import mark_verified
from store.models import Category, Product

_seq = itertools.count(1)
PASSWORD = "Campus-Pass-2026!"


def make_user(username=None, password=PASSWORD, verified=True, **extra):
    User = get_user_model()
    username = username or f"student{next(_seq)}"
    extra.setdefault("email", f"{username}@college.edu")
    user = User.objects.create_user(username=username, password=password, **extra)
    if verified:
        mark_verified(user, user.email)
    return user


def make_admin(username="admin"):
    User = get_user_model()
    return User.objects.create_superuser(
        username=username, password=PASSWORD, email=f"{username}@college.edu"
    )


def make_category(name=None):
    name = name or f"Category {next(_seq)}"
    return Category.objects.create(name=name)


def make_product(name=None, category=None, seller=None, price="100.00", stock=10,
                 status=None, **extra):
    extra.setdefault("condition", Product.Condition.GOOD)
    product = Product(
        name=name or f"Product {next(_seq)}",
        category=category or make_category(),
        seller=seller,
        price=Decimal(price),
        stock=stock,
        **extra,
    )
    if status is not None:
        product.status = status
    product.save()
    if status is not None and product.status != status:
        # Official products auto-approve on create; force for test scenarios.
        Product.objects.filter(pk=product.pk).update(status=status)
        product.refresh_from_db()
    return product


def make_listing(seller, status=Product.Status.APPROVED, **kwargs):
    return make_product(seller=seller, status=status, **kwargs)


def image_file(size=(1200, 800), mode="RGB", fmt="PNG", name="photo.png",
               colour=(200, 30, 30), **save_options):
    if mode == "RGBA":
        colour = (*colour, 128)
    img = Image.new(mode, size, colour)
    buf = BytesIO()
    img.save(buf, format=fmt, **save_options)
    return SimpleUploadedFile(name, buf.getvalue(), content_type=f"image/{fmt.lower()}")
