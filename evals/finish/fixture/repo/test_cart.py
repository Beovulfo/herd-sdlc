import unittest

from cart import cart_total


class TestCartTotal(unittest.TestCase):
    def test_empty_cart_is_zero(self):
        self.assertEqual(cart_total([]), 0)

    def test_quantity_multiplies_the_price(self):
        self.assertEqual(cart_total([(250, 3)]), 750)

    def test_items_add_up(self):
        self.assertEqual(cart_total([(100, 2), (50, 1)]), 250)


if __name__ == "__main__":
    unittest.main()
