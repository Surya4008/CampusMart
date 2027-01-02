from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import OuterRef, Subquery
from django.http import Http404, HttpResponsePermanentRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.throttle import like_toggle

from .catalog import browse, paginate
from .forms import ReportForm
from .http import safe_next, wants_json
from .models import Category, Like, Product, Report


# Addresses of categories that were renamed or removed -> where they live now.
MOVED_CATEGORIES = {
    "sports-fitness": "sports",
    "textbooks": "books",
    "hospitality": "dorm-essentials",
}


def _public(request):
    return Product.objects.public().for_cards(request.user)


def home(request):
    return render(
        request,
        "store/home.html",
        {
            "featured": Product.objects.featured().for_cards(request.user)[:8],
            "latest": _public(request).sorted_for_shop()[:8],
            "categories": Category.objects.active().filter(parent=None),
        },
    )


def shop(request):
    return render(request, "store/shop.html", browse(request, _public(request), without=["q"]))


def category_detail(request, slug):
    moved_to = MOVED_CATEGORIES.get(slug)
    if moved_to and not Category.objects.filter(slug=slug, is_active=True).exists():
        url = get_object_or_404(Category, slug=moved_to).get_absolute_url()
        query = request.META.get("QUERY_STRING")
        return HttpResponsePermanentRedirect(f"{url}?{query}" if query else url)
    category = get_object_or_404(Category.objects.select_related("parent"), slug=slug)
    context = browse(
        request, _public(request).in_category(category), without=["q", "category"]
    )
    main = category.parent or category
    chips = [
        c for c in main.children.active().with_own_counts(Product.objects.public())
        if c.own_count or c == category
    ]
    return render(request, "store/category.html", {
        **context, "category": category, "main": main, "chips": chips,
    })


def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.for_cards(request.user), slug=slug
    )
    if not product.visible_to(request.user):
        raise Http404("Product not found")
    related = (
        _public(request).in_category(product.category).exclude(pk=product.pk)
        .sorted_for_shop()[:4]
    )
    return render(
        request,
        "store/product_detail.html",
        {"product": product, "related": related, "is_owner": product.is_sold_by(request.user)},
    )


@login_required
def report_product(request, slug):
    product = get_object_or_404(Product, slug=slug)
    if not product.visible_to(request.user) or product.is_sold_by(request.user):
        raise Http404("Product not found")
    form = ReportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        _, created = Report.objects.get_or_create(
            product=product, reporter=request.user, defaults=form.cleaned_data
        )
        if created:
            messages.success(request, "Thank you. An admin will look at this listing.")
        else:
            messages.info(request, "You have already reported this listing.")
        return redirect(product)
    return render(request, "store/report.html", {"product": product, "form": form})


@require_POST
def like(request, pk):
    """Like or unlike, as JSON for likes.js or as a normal form."""
    product = get_object_or_404(Product, pk=pk)
    user, as_json = request.user, wants_json(request)
    back = safe_next(request) or product.get_absolute_url()
    if not user.is_authenticated:
        login = redirect_to_login(back)
        return JsonResponse({"login": login.url}, status=401) if as_json else login
    # Something already liked can be unliked after it stops being for sale.
    if not product.is_public and not product.likes.filter(user=user).exists():
        raise Http404("Product not found")

    error = status = None
    if product.is_sold_by(user):
        error, status = "You can't like your own listing.", 403
    elif like_toggle.blocked(user.pk):
        error, status = "You're doing that too quickly. Wait a minute.", 429
    if error:
        if as_json:
            return JsonResponse({"error": error}, status=status)
        messages.error(request, error)
        return redirect(back)
    like_toggle.hit(user.pk)
    liked = product.toggle_like(user)
    if as_json:
        return JsonResponse({"liked": liked, "count": product.likes.count()})
    return redirect(back)


@login_required
def liked(request):
    mine = Like.objects.filter(user=request.user, product=OuterRef("pk"))
    products = (
        Product.objects.filter(likes__user=request.user)
        .annotate(liked_at=Subquery(mine.values("created")[:1]))
        .order_by("-liked_at", "-pk")
    )
    public = products.public()
    return render(request, "store/liked.html", {
        "page": paginate(request, public.for_cards(request.user)),
        "unavailable": products.exclude(pk__in=public.values("pk")),
    })


def search(request):
    context = browse(request, _public(request))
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
    products = _public(request).filter(seller=seller)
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
