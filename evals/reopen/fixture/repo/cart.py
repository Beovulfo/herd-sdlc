"""Cart totals in cents."""


def cart_total(items):
    """The total in cents of (price_cents, quantity) pairs."""
    return sum(price * quantity for price, quantity in items)
