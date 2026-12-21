from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from .models import Category, Product

PAGE_SIZE = 12


def _paginate(request, queryset):
    return Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))


def _public():
    return Product.objects.public().select_related("category", "seller")


def home(request):
    return render(
        request,
        "store/home.html",
        {
            "featured": _public().filter(is_featured=True)[:8],
            "latest": _public()[:8],
            "categories": Category.objects.all(),
        },
    )


def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug)
    products = _public().filter(category=category)
    return render(
        request,
        "store/category.html",
        {"category": category, "page": _paginate(request, products)},
    )


def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.select_related("category", "seller"), slug=slug
    )
    if not product.visible_to(request.user):
        raise Http404("Product not found")
    related = (
        _public().filter(category=product.category).exclude(pk=product.pk)[:4]
    )
    is_owner = (
        request.user.is_authenticated and product.seller_id == request.user.id
    )
    return render(
        request,
        "store/product_detail.html",
        {"product": product, "related": related, "is_owner": is_owner},
    )


def search(request):
    query = " ".join(request.GET.get("q", "").split())[:100]
    category_slug = request.GET.get("category", "")
    products = _public()
    category = None
    if category_slug:
        category = Category.objects.filter(slug=category_slug).first()
        if category:
            products = products.filter(category=category)
    if query:
        for term in query.split():
            products = products.filter(
                Q(name__icontains=term) | Q(description__icontains=term)
            )
    elif not category:
        products = products.none()
    return render(
        request,
        "store/search.html",
        {
            "query": query,
            "category": category,
            "page": _paginate(request, products),
        },
    )


def seller_profile(request, username):
    seller = get_object_or_404(get_user_model(), username=username, is_active=True)
    products = _public().filter(seller=seller)
    return render(
        request,
        "store/seller_profile.html",
        {"seller": seller, "page": _paginate(request, products)},
    )


def privacy(request):
    return render(request, "store/privacy.html")
