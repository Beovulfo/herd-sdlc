"""A tiny shopping cart. Prices are whole cents."""


def cart_total(items):
    """The total in cents of items, each a dict with price_cents and quantity."""
    return sum(item["price_cents"] for item in items)
