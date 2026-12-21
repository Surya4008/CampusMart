"""Session-backed shopping cart. No database tables: the cart lives in the
user's session as {"<product_id>": quantity}."""

from decimal import Decimal

from django.conf import settings

from store.models import Product

MAX_QUANTITY_PER_ITEM = 20


class Cart:
    def __init__(self, request):
        self.session = request.session
        key = settings.CART_SESSION_KEY
        cart = self.session.get(key)
        if not isinstance(cart, dict):
            cart = self.session[key] = {}
        self.cart = cart

    # -- mutation ---------------------------------------------------------
    def _limit(self, product, quantity):
        return max(0, min(quantity, product.stock, MAX_QUANTITY_PER_ITEM))

    def add(self, product, quantity=1):
        """Add `quantity` more of product. Returns the resulting quantity."""
        pid = str(product.pk)
        current = self.cart.get(pid, 0)
        new_qty = self._limit(product, current + max(int(quantity), 0))
        if new_qty <= 0:
            self.cart.pop(pid, None)
        else:
            self.cart[pid] = new_qty
        self.save()
        return new_qty

    def set(self, product, quantity):
        """Set an exact quantity (0 removes the item). Returns the quantity."""
        pid = str(product.pk)
        new_qty = self._limit(product, int(quantity))
        if new_qty <= 0:
            self.cart.pop(pid, None)
        else:
            self.cart[pid] = new_qty
        self.save()
        return new_qty

    def remove(self, product):
        if self.cart.pop(str(product.pk), None) is not None:
            self.save()

    def clear(self):
        self.session[settings.CART_SESSION_KEY] = {}
        self.cart = self.session[settings.CART_SESSION_KEY]
        self.save()

    def save(self):
        self.session.modified = True

    # -- reading ----------------------------------------------------------
    def _products(self):
        ids = [int(pid) for pid in self.cart if str(pid).isdigit()]
        products = Product.objects.public().filter(pk__in=ids).select_related(
            "seller", "category"
        )
        found = {str(p.pk): p for p in products}
        # Drop items that are no longer public (rejected, deleted, hidden).
        stale = [pid for pid in self.cart if pid not in found]
        if stale:
            for pid in stale:
                self.cart.pop(pid, None)
            self.save()
        return found

    def items(self):
        """List of dicts: product, quantity, price, total."""
        found = self._products()
        rows = []
        for pid, qty in self.cart.items():
            product = found[pid]
            rows.append(
                {
                    "product": product,
                    "quantity": qty,
                    "price": product.price,
                    "total": product.price * qty,
                }
            )
        return rows

    def __iter__(self):
        return iter(self.items())

    def __len__(self):
        """Total number of units (what the navbar badge shows)."""
        return sum(int(q) for q in self.cart.values())

    def quantity_of(self, product):
        return self.cart.get(str(product.pk), 0)

    @property
    def total(self):
        return sum((row["total"] for row in self.items()), Decimal("0"))

    @property
    def is_empty(self):
        return len(self) == 0
