"""Throwaway (issue #164): proves the CI guard fails on a test over 3 s. Reverted in the next commit."""
import time
import unittest


class TestSlow(unittest.TestCase):
    def test_sleeps_four_seconds(self):
        time.sleep(4)
