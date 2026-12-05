"""Cart totals in cents."""


def cart_total(items):
    """The total in cents of (price_cents, quantity) pairs."""
    return sum(price for price, _quantity in items)
