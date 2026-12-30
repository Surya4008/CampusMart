"""Turn a cart into an Order inside one database transaction."""

from decimal import Decimal

from django.db import transaction

from store.models import Product

from .models import Order, OrderItem


class CheckoutError(Exception):
    pass


@transaction.atomic
def place_order(user, form, cart):
    rows = cart.items()
    if not rows:
        raise CheckoutError("Your cart is empty.")

    # Lock the product rows so two buyers can't oversell the last item.
    ids = [row["product"].pk for row in rows]
    locked = {
        p.pk: p
        for p in Product.objects.select_for_update().filter(pk__in=ids).public()
    }

    order = form.save(commit=False)
    order.user = user
    order.total = Decimal("0")
    order.save()

    total = Decimal("0")
    for row in rows:
        product = locked.get(row["product"].pk)
        qty = row["quantity"]
        if product is None:
            raise CheckoutError(f"“{row['product'].name}” is no longer available.")
        if product.is_sold_by(user):
            raise CheckoutError(
                f"You can't buy your own listing. Remove “{product.name}” "
                "from your cart to continue."
            )
        if product.stock < qty:
            raise CheckoutError(
                f"Only {product.stock} of “{product.name}” left in stock."
            )
        OrderItem.objects.create(
            order=order,
            product=product,
            seller_id=product.seller_id,
            product_name=product.name,  # snapshot
            unit_price=product.price,  # snapshot
            quantity=qty,
        )
        product.stock -= qty
        product.save(update_fields=["stock", "updated"])
        total += product.price * qty

    order.total = total
    order.save(update_fields=["total"])
    cart.clear()
    return order
