import os
import random
import tempfile
import time
import unittest

from busplanner import load_network, plan
from tests.support import big_network, run_cli, to_text


class SpeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = big_network(random.Random(11))
        directory = tempfile.mkdtemp()
        cls.path = os.path.join(directory, "big.txt")
        with open(cls.path, "w", encoding="utf-8") as handle:
            handle.write(to_text(data))

    def test_cli_run_within_ten_seconds(self):
        start = time.perf_counter()
        result = run_cli([self.path, "S0", "S100", "08:00"])
        elapsed = time.perf_counter() - start
        self.assertIn(result.returncode, (0, 1), result.stderr)
        self.assertLessEqual(elapsed, 10.0, f"CLI took {elapsed:.2f} s")

    def test_query_after_load_within_two_seconds(self):
        network = load_network(self.path)
        network.connections()
        worst = 0.0
        for origin, dest in [("S0", "S4999"), ("S1", "S2500"), ("S77", "S4000"), ("S3", "S3")]:
            start = time.perf_counter()
            plan(network, origin, dest, "09:00", 3)
            worst = max(worst, time.perf_counter() - start)
        self.assertLessEqual(worst, 2.0, f"slowest query {worst:.2f} s")


if __name__ == "__main__":
    unittest.main()
