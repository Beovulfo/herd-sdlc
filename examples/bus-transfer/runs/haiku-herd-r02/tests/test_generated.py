"""C1: arrival and legs equal an independent brute-force oracle on random networks."""
import random
import unittest

from tests.test_support import SHAPES, gen_network, hms, load_planner, oracle, random_queries


def check_legs(tc, raw, start, dest, dep, mc, res):
    """Every returned leg must be a real timetable ride, chained and respecting the change time."""
    legs = res["legs"]
    if not legs:
        tc.assertEqual(start, dest)
        tc.assertEqual(res["arrival"], dep)
        return
    trips = {(r["id"], t["id"]): (r["stops"], t["times"]) for r in raw["routes"] for t in r["trips"]}
    for i, leg in enumerate(legs):
        stops, times = trips[(leg["route"], leg["trip"])]
        seq = [(s, hms(t)) for s, t in zip(stops, times) if t is not None]
        ok = any(seq[a] == (leg["from"], leg["board"]) and seq[b] == (leg["to"], leg["alight"])
                 for a in range(len(seq)) for b in range(a + 1, len(seq)))
        tc.assertTrue(ok, f"leg {leg} is not a ride of its trip")
        if i == 0:
            tc.assertEqual(leg["from"], start)
            tc.assertGreaterEqual(leg["board"], dep)
        else:
            prev = legs[i - 1]
            tc.assertEqual(prev["to"], leg["from"])
            tc.assertNotEqual((prev["route"], prev["trip"]), (leg["route"], leg["trip"]))
            tc.assertGreaterEqual(leg["board"] - prev["alight"], mc)
    tc.assertEqual(legs[-1]["to"], dest)
    tc.assertEqual(res["arrival"], legs[-1]["alight"])


class GeneratedNetworks(unittest.TestCase):
    def test_arrival_and_legs_match_oracle(self):
        planner = load_planner()
        rng = random.Random(20260)
        checked = found = 0
        for shape in SHAPES:
            for _ in range(45):
                raw = gen_network(rng, shape)
                net = planner.build_network(raw)
                for start, dest, dep, mc in random_queries(rng, raw, 3):
                    want = oracle(raw, start, dest, dep, mc)
                    res = planner.find_journey(net, start, dest, dep, mc)
                    context = f"{shape} {start}->{dest} at {dep} mc={mc}"
                    if want is None:
                        self.assertIsNone(res, context)
                    else:
                        self.assertIsNotNone(res, context)
                        self.assertEqual(res["arrival"], want, context)
                        check_legs(self, raw, start, dest, dep, mc, res)
                        found += 1
                    checked += 1
        self.assertGreater(checked, 500)
        self.assertGreater(found, 100)


if __name__ == "__main__":
    unittest.main()
