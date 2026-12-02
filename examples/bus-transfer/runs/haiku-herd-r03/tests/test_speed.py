"""C4 (speed): 20 queries on the 60000-trip network each answer in under 5 s."""

import random
import time
import unittest

from busplanner import Timetable, plan
from tests.helpers import big_model, network_of

LIMIT_SECONDS = 5.0


class TestSpeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.timetable = Timetable(network_of(big_model()))

    def test_twenty_queries_each_under_five_seconds(self):
        rng = random.Random(5)
        slowest = 0.0
        for _ in range(20):
            origin, dest = rng.randrange(1351), rng.randrange(1351)
            depart = f"{rng.randrange(0, 24):02d}:{rng.randrange(0, 60):02d}"
            started = time.perf_counter()
            plan(self.timetable, f"S{origin}", f"S{dest}", depart)
            elapsed = time.perf_counter() - started
            slowest = max(slowest, elapsed)
            self.assertLess(elapsed, LIMIT_SECONDS, f"{origin}->{dest} at {depart}")
        print(f"\nslowest query: {slowest:.3f} s")


if __name__ == "__main__":
    unittest.main()
