from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from accounts.students import verified_student_required
from cart.cart import Cart

from .forms import CheckoutForm
from .models import Order
from .services import CheckoutError, place_order


@verified_student_required
def checkout(request):
    cart = Cart(request)
    items = cart.items()
    if not items:
        messages.info(request, "Your cart is empty.")
        return redirect("cart:detail")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            try:
                order = place_order(request.user, form, cart)
            except CheckoutError as exc:
                messages.error(request, str(exc))
                return redirect("cart:detail")
            messages.success(request, f"Thank you! Order {order.number} was placed.")
            return redirect(order.get_absolute_url())
    else:
        user = request.user
        form = CheckoutForm(
            initial={"full_name": user.get_full_name(), "email": user.email}
        )
    return render(
        request,
        "orders/checkout.html",
        {"form": form, "items": items, "cart_total": sum(i["total"] for i in items)},
    )


@login_required
def order_list(request):
    orders = request.user.orders.prefetch_related("items")
    return render(request, "orders/list.html", {"orders": orders})


@login_required
def order_detail(request, number):
    order = get_object_or_404(
        Order.objects.prefetch_related("items__product", "items__seller__student_profile"),
        number=number, user=request.user
    )
    return render(request, "orders/detail.html", {"order": order})
