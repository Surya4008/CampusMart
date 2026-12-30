"""Public order numbers such as CM-20261229-7F3K9Q.

Kept free of model imports because the backfill migration uses it too.
"""

import secrets

# No 0/O or 1/I, which are easily confused when read aloud or copied.
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def generate_order_number(day):
    code = "".join(secrets.choice(ALPHABET) for _ in range(6))
    return f"CM-{day:%Y%m%d}-{code}"
