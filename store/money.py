"""How every price on the site is written."""

from decimal import ROUND_HALF_UP, Decimal


def rupees(amount):
    """Decimal('119999') -> '₹1,19,999'. Paise are shown only when there are any."""
    amount = Decimal(amount).quantize(Decimal("0.01"), ROUND_HALF_UP)
    whole, paise = f"{abs(amount):.2f}".split(".")
    groups = [whole[-3:]]
    rest = whole[:-3]
    while rest:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    sign = "-" if amount < 0 else ""
    return f"{sign}₹{','.join(groups)}{'' if paise == '00' else '.' + paise}"
