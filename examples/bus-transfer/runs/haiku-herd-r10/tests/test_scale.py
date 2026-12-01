"""C3 scale: 30000 stops and 600000 connections, parse and query under 10 seconds."""
import random
import time
import unittest

from tests import _gen as g
import planner


class Scale(unittest.TestCase):
    def test_large_network_under_ten_seconds(self):
        rng = random.Random(7)
        stops = [f"S{i}" for i in range(30000)]
        routes = {}
        for r in range(4000):
            routes[f"R{r}"] = [rng.choice(stops) for _ in range(10)]
        trips = []
        for rid, seq in routes.items():
            for k in range(17):
                t = rng.randint(0, 1200)
                arr = []
                for i in range(len(seq)):
                    if i:
                        t += rng.randint(1, 12)
                    arr.append(t)
                trips.append((f"{rid}t{k}", rid, seq, arr, arr))
        # about 66000 trips * 9 legs = about 600000 connections
        query_from = routes["R0"][0]
        query_to = routes["R1"][-1]
        text = g.render(stops, routes, trips, (query_from, query_to, 0))
        start = time.perf_counter()
        net, (a, b, d) = planner.load(text)
        res = planner.plan(net, a, b, d, 3)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 10.0, f"took {elapsed:.2f} s")
        if res is not None:
            lines = [f"ride {t} {f} {g.fmt(dp)} {to} {g.fmt(ar)}" for t, f, dp, to, ar in res[1]]
            self.assertIsNone(g.check_journey(lines, trips, a, b, d, 3, res[0]))

    def test_same_network_as_flat_legs_under_ten_seconds(self):
        rng = random.Random(8)
        stops = [f"S{i}" for i in range(30000)]
        routes = {f"R{r}": [rng.choice(stops) for _ in range(10)] for r in range(4000)}
        trips = []
        for rid, seq in routes.items():
            for k in range(17):
                t = rng.randint(0, 1200)
                arr = [t]
                for _ in range(len(seq) - 1):
                    t += rng.randint(1, 12)
                    arr.append(t)
                trips.append((f"{rid}t{k}", None, seq, arr, arr))  # written as flat legs
        text = g.render(stops, {}, trips, (routes["R0"][0], routes["R1"][-1], 0))
        start = time.perf_counter()
        net, (a, b, d) = planner.load(text)
        res = planner.plan(net, a, b, d, 3)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 10.0, f"took {elapsed:.2f} s")
        if res is not None:
            lines = [f"ride {t} {f} {g.fmt(dp)} {to} {g.fmt(ar)}" for t, f, dp, to, ar in res[1]]
            self.assertIsNone(g.check_journey(lines, trips, a, b, d, 3, res[0]))


if __name__ == "__main__":
    unittest.main()
