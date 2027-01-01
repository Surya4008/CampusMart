"""Seller dashboard: students manage their own listings and see their sales."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum, F
from django.shortcuts import get_object_or_404, redirect, render

from orders.models import OrderItem

from .forms import ProductForm
from .models import Product


def _own_product(request, pk):
    # Strict ownership: anyone else's product (or official items) => 404.
    return get_object_or_404(Product, pk=pk, seller=request.user)


@login_required
def dashboard(request):
    listings = Product.objects.filter(seller=request.user).select_related("category")
    stats = listings.aggregate(
        total=Count("id"),
        approved=Count("id", filter=Q(status=Product.Status.APPROVED)),
        pending=Count("id", filter=Q(status=Product.Status.PENDING)),
        rejected=Count("id", filter=Q(status=Product.Status.REJECTED)),
    )
    sales = OrderItem.objects.filter(seller=request.user).aggregate(
        units=Sum("quantity"), revenue=Sum(F("unit_price") * F("quantity"))
    )
    return render(
        request,
        "seller/dashboard.html",
        {"listings": listings, "stats": stats, "sales": sales, "tab": "listings"},
    )


@login_required
def seller_orders(request):
    items = (
        OrderItem.objects.filter(seller=request.user)
        .select_related("order", "order__user", "product")
        .order_by("-order__created")
    )
    return render(
        request, "seller/orders.html", {"items": items, "tab": "orders"}
    )


@login_required
def product_create(request):
    form = ProductForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        product = form.save(commit=False)
        product.seller = request.user
        product.status = Product.Status.PENDING
        product.save()
        messages.success(
            request,
            f"“{product.name}” was submitted. An admin will review it before it appears in the shop.",
        )
        return redirect("seller:dashboard")
    return render(request, "seller/product_form.html", {"form": form, "is_new": True})


@login_required
def product_edit(request, pk):
    product = _own_product(request, pk)
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == "POST" and form.is_valid():
        product = form.save(commit=False)
        # Any edit goes back through moderation.
        product.status = Product.Status.PENDING
        product.rejected_reason = ""
        product.save()
        messages.success(
            request,
            f"“{product.name}” was updated. An admin will review it before it "
            "appears in the shop again.",
        )
        return redirect("seller:dashboard")
    return render(
        request,
        "seller/product_form.html",
        {"form": form, "product": product, "is_new": False},
    )


@login_required
def product_delete(request, pk):
    product = _own_product(request, pk)
    if request.method == "POST":
        name = product.name
        product.delete()
        messages.success(request, f"“{name}” was deleted.")
        return redirect("seller:dashboard")
    return render(request, "seller/product_confirm_delete.html", {"product": product})
