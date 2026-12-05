def test_one_unit_of_each():
    from cart import cart_total

    assert cart_total([{"price_cents": 250, "quantity": 1}, {"price_cents": 99, "quantity": 1}]) == 349


def test_an_empty_cart():
    from cart import cart_total

    assert cart_total([]) == 0
