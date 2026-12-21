from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from store.models import Product

from .cart import Cart


def _wants_json(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest" or (
        "application/json" in request.headers.get("accept", "")
    )


def _parse_quantity(value, default=1):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _back(request, fallback="cart:detail"):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(
        nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(nxt)
    return redirect(fallback)


def _respond(request, cart, message, level=messages.SUCCESS, ok=True):
    if _wants_json(request):
        return JsonResponse(
            {
                "ok": ok,
                "message": message,
                "cart_count": len(cart),
                "cart_total": str(cart.total),
            },
            status=200 if ok else 400,
        )
    messages.add_message(request, level, message)
    return _back(request)


def cart_detail(request):
    cart = Cart(request)
    items = cart.items()
    return render(
        request,
        "cart/detail.html",
        {"items": items, "cart_total": sum((i["total"] for i in items), 0)},
    )


@require_POST
def cart_add(request, product_id):
    cart = Cart(request)
    product = get_object_or_404(Product.objects.public(), pk=product_id)
    if not product.in_stock:
        return _respond(
            request, cart, f"Sorry, “{product.name}” is out of stock.",
            messages.WARNING, ok=False,
        )
    if request.user.is_authenticated and product.seller_id == request.user.id:
        return _respond(
            request, cart, "You can't buy your own listing.", messages.WARNING, ok=False
        )
    before = cart.quantity_of(product)
    qty = max(_parse_quantity(request.POST.get("quantity"), 1), 1)
    after = cart.add(product, qty)
    if after == before:
        return _respond(
            request, cart,
            f"Only {after} of “{product.name}” can be added (stock limit).",
            messages.WARNING, ok=False,
        )
    if after < before + qty:
        return _respond(
            request, cart,
            f"Added “{product.name}” to your cart (limited to {after} in stock).",
            messages.WARNING,
        )
    return _respond(request, cart, f"Added “{product.name}” to your cart.")


@require_POST
def cart_update(request, product_id):
    cart = Cart(request)
    product = get_object_or_404(Product.objects.public(), pk=product_id)
    qty = _parse_quantity(request.POST.get("quantity"), cart.quantity_of(product))
    new_qty = cart.set(product, qty)
    if new_qty == 0:
        return _respond(request, cart, f"Removed “{product.name}” from your cart.")
    if new_qty < qty:
        return _respond(
            request, cart,
            f"Quantity for “{product.name}” limited to {new_qty}.", messages.WARNING,
        )
    return _respond(request, cart, f"Updated quantity for “{product.name}”.")


@require_POST
def cart_remove(request, product_id):
    cart = Cart(request)
    product = Product.objects.filter(pk=product_id).first()
    cart.cart.pop(str(product_id), None)
    cart.save()
    name = product.name if product else "item"
    return _respond(request, cart, f"Removed “{name}” from your cart.")


@require_POST
def cart_clear(request):
    cart = Cart(request)
    cart.clear()
    return _respond(request, cart, "Your cart is now empty.", messages.INFO)
