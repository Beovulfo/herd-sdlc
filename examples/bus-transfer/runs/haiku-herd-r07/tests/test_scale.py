"""C4: one query on a network of 10000 stops, 800 routes and 600000 stop-times runs in under 10 s."""

import os
import json
import random
import tempfile
import time
import unittest

from tests import support as S

STOPS = 10000
ROUTES = 800
ROUTE_STOPS = 25
TRIPS = 30
LIMIT_S = 10.0


def build_big(rng):
    stops = [f"S{i}" for i in range(STOPS)]
    routes = []
    for r in range(ROUTES):
        seq = rng.sample(range(STOPS), ROUTE_STOPS)
        trips = []
        for _ in range(TRIPS):
            t = rng.randrange(360, 1200)
            times = [t]
            for _ in range(ROUTE_STOPS - 1):
                t += rng.randrange(1, 4)
                times.append(t)
            trips.append(times)
        routes.append({"id": f"R{r}", "stops": [f"S{i}" for i in seq], "trips": trips})
    # A guaranteed journey: R0 from src to mid, R1 from mid to dst, changing at mid.
    src, mid, dst = "S1", "S2", "S3"
    routes[0] = {"id": "R0", "stops": [src, mid] + [f"S{i}" for i in range(10, 33)],
                 "trips": [[400 + 2 * k for k in range(ROUTE_STOPS)] for _ in range(TRIPS)]}
    routes[1] = {"id": "R1", "stops": [mid, dst] + [f"S{i}" for i in range(40, 63)],
                 "trips": [[410 + k * 2 for k in range(ROUTE_STOPS)] for _ in range(TRIPS)]}
    model = {"stops": stops, "routes": routes}
    return model, src, dst


def to_big_doc(model, src, dst, depart):
    routes = [{"id": r["id"], "stops": r["stops"],
               "trips": [[S.hm(t) for t in trip] for trip in r["trips"]]} for r in model["routes"]]
    return {"stops": model["stops"], "routes": routes,
            "query": {"from": src, "to": dst, "depart": S.hm(depart)}}


class TestScale(unittest.TestCase):
    def test_big_network_one_query_under_ten_seconds(self):
        rng = random.Random(7)
        model, src, dst = build_big(rng)
        stop_times = sum(len(t) for r in model["routes"] for t in r["trips"])
        self.assertEqual(stop_times, 600000)
        path = S.write_doc(to_big_doc(model, src, dst, 390))

        started = time.monotonic()
        code, out, err = S.run_cli(path)
        elapsed = time.monotonic() - started

        self.assertLess(elapsed, LIMIT_S, f"took {elapsed:.2f} s")
        self.assertEqual(code, 0, err)
        arrival = S.check_output(out, model["routes"], src, dst, 390, 3)
        expected = S.oracle(model["routes"], src, dst, 390, 3)
        self.assertEqual(arrival, expected)


if __name__ == "__main__":
    unittest.main()
