import unittest

from cart import cart_total, describe


class TestCart(unittest.TestCase):
    def test_quantity_multiplies_the_price(self):
        self.assertEqual(cart_total([(250, 3)]), 750)

    def test_describe(self):
        self.assertEqual(describe([(250, 3), (100, 1)]), "250x3, 100x1")


if __name__ == "__main__":
    unittest.main()
