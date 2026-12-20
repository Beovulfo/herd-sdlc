import unittest

from shop.cart import cart_total


class TestCartTotal(unittest.TestCase):
    def test_quantity_multiplies_the_price(self):
        self.assertEqual(cart_total([(250, 3)]), 750)


if __name__ == "__main__":
    unittest.main()
