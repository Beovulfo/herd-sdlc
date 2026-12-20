import unittest

from auth.session import is_valid


class TestSession(unittest.TestCase):
    def test_valid_before_expiry(self):
        self.assertTrue(is_valid({"expires_at": 100}, 50))

    def test_expired_after_expiry(self):
        self.assertFalse(is_valid({"expires_at": 100}, 101))


if __name__ == "__main__":
    unittest.main()
