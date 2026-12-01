"""C4 and C5: a 5000 stop, 500 route, 400k stop time network answers within budget,
and growing the network 4 times does not cost more than about 8 times the time."""

import os
import random
import tempfile
import time
import unittest

from tests.helpers import fmt, run_cli

BIG = dict(stops=5000, routes=500, per_route=20, trips=40)     # 400,000 stop times
SMALL = dict(stops=1250, routes=125, per_route=20, trips=40)   # 100,000 stop times
BUDGET_S = 20.0
MAX_GROWTH = 8.0


def big_network_text(rng, stops, routes, per_route, trips):
    lines = [f"stop S{i}" for i in range(stops)]
    trip_lines = []
    for r in range(routes):
        chosen = rng.sample(range(stops), per_route)
        rid = f"R{r}"
        lines.append(f"route {rid} " + " ".join(f"S{s}" for s in chosen))
        for k in range(trips):
            t = rng.randint(360, 1200) + 5 * k
            times = [t]
            for _ in range(per_route - 1):
                t += rng.randint(1, 4)
                times.append(t)
            trip_lines.append(f"trip {rid} " + " ".join(fmt(x) for x in times))
    return "\n".join(lines + trip_lines) + "\n"


def _write(d, name, text):
    path = os.path.join(d, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class TestScale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = random.Random(4242)
        cls._tmp = tempfile.TemporaryDirectory()
        cls.big = _write(cls._tmp.name, "big.txt", big_network_text(rng, **BIG))
        cls.small = _write(cls._tmp.name, "small.txt", big_network_text(rng, **SMALL))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _timed(self, path, args):
        start = time.perf_counter()
        result = run_cli(path, *args)
        return time.perf_counter() - start, result

    def test_three_queries_on_big_network_within_budget(self):
        queries = [("S1", "S4321", "08:00"), ("S77", "S3000", "09:30"),
                   ("S4999", "S12", "07:15")]
        start = time.perf_counter()
        for origin, dest, depart in queries:
            result = run_cli(self.big, "--from", origin, "--to", dest, "--depart", depart)
            self.assertIn(result.returncode, (0, 3), result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, BUDGET_S, f"3 queries took {elapsed:.1f}s")

    def test_growth_four_times_costs_at_most_about_eight_times(self):
        args = ["--from", "S1", "--to", "S100", "--depart", "08:00"]
        small = min(self._timed(self.small, args)[0] for _ in range(2))
        big = min(self._timed(self.big, args)[0] for _ in range(2))
        ratio = big / small
        self.assertLessEqual(ratio, MAX_GROWTH,
                             f"small {small:.2f}s, big {big:.2f}s, ratio {ratio:.1f}")


if __name__ == "__main__":
    unittest.main()
