from .cart import Cart


def cart(request):
    """Expose the cart item count to every template (navbar badge)."""
    if not hasattr(request, "session"):
        return {"cart_count": 0}
    c = Cart(request)
    if c.cart:
        c._products()  # prune items that are no longer for sale
    return {"cart_count": len(c)}
