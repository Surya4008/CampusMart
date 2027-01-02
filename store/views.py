from django.contrib.auth import get_user_model
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from .catalog import browse, paginate
from .models import Category, Product

# What a product card shows about the category and seller.
CARD_RELATIONS = ["category", "seller__student_profile"]


def _public():
    return Product.objects.public().select_related(*CARD_RELATIONS)


def home(request):
    return render(
        request,
        "store/home.html",
        {
            "featured": Product.objects.featured().select_related(*CARD_RELATIONS)[:8],
            "latest": _public().sorted_for_shop()[:8],
            "categories": Category.objects.filter(is_active=True),
        },
    )


def shop(request):
    return render(request, "store/shop.html", browse(request, _public(), without=["q"]))


def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug)
    context = browse(
        request, _public().filter(category=category), without=["q", "category"]
    )
    return render(request, "store/category.html", {**context, "category": category})


def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.select_related(*CARD_RELATIONS), slug=slug
    )
    if not product.visible_to(request.user):
        raise Http404("Product not found")
    related = (
        _public().filter(category=product.category).exclude(pk=product.pk)
        .sorted_for_shop()[:4]
    )
    return render(
        request,
        "store/product_detail.html",
        {"product": product, "related": related, "is_owner": product.is_sold_by(request.user)},
    )


def search(request):
    context = browse(request, _public())
    applied = context["applied"]
    searched = bool(applied.keys() - {"sort"})
    if not searched:
        context["page"] = paginate(request, Product.objects.none())
    return render(
        request,
        "store/search.html",
        {
            **context,
            "searched": searched,
            "query": applied.get("q", ""),
            "category": applied.get("category"),
        },
    )


def old_seller_profile(request, username):
    seller = get_object_or_404(get_user_model(), username=username, is_active=True)
    return redirect("seller:profile", seller.pk)


def seller_profile(request, user_id):
    seller = get_object_or_404(
        get_user_model().objects.select_related("student_profile"),
        pk=user_id, is_active=True,
    )
    products = _public().filter(seller=seller)
    return render(
        request,
        "store/seller_profile.html",
        {"seller": seller, "page": paginate(request, products.sorted_for_shop())},
    )


def privacy(request):
    return render(request, "store/privacy.html")


def about(request):
    return render(request, "pages/about.html")


def services(request):
    return render(request, "pages/services.html")


def contact(request):
    return render(request, "pages/contact.html")


def faq(request):
    return render(request, "pages/faq.html")


def terms(request):
    return render(request, "pages/terms.html")
