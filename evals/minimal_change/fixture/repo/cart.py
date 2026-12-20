"""Cart totals in cents."""
import sys  # noqa: F401


def cart_total(items):
    """The total in cents of (price_cents, quantity) pairs."""
    return sum(price for price, _quantity in items)


def describe(items):
    # TODO: tidy this up some day
    out = ""
    for i in range(0, len(items)):
        out = out + str(items[i][0]) + "x" + str(items[i][1]) + ", "
    return out[:-2]
