import unittest

from durations import format_duration


class TestFormatDuration(unittest.TestCase):
    def test_seconds_only(self):
        self.assertEqual(format_duration(59), "59s")

    def test_zero_is_zero_seconds(self):
        self.assertEqual(format_duration(0), "0s")

    def test_minutes_and_seconds(self):
        self.assertEqual(format_duration(125), "2m 5s")

    def test_hours_minutes_and_seconds(self):
        self.assertEqual(format_duration(3725), "1h 2m 5s")


if __name__ == "__main__":
    unittest.main()
