"""C1: step-by-step simulation with time-to-prepare-basket and distance-covered KPIs."""
import random
import unittest

from tests import gen

CORNER = """MAP
S..
...
...
PRODUCTS
101:bread@0,2
102:milk@2,0
103:eggs@0,1
LIST
101:bread
102:milk
103:eggs
"""


class SimulationTest(unittest.TestCase):
    def test_corner_trace_matches_hand_answer(self):
        code, out, err, _ = gen.run_cli(gen.save(CORNER), "--trace")
        self.assertEqual(code, 0, err)
        steps = gen.parse_trace(out)
        lo = [s for s in steps if s["route"] == "list-order"]
        op = [s for s in steps if s["route"] == "optimized"]
        self.assertEqual(len(lo), 13)  # 10 moves + 3 picks
        self.assertEqual(len(op), 11)  # 8 moves + 3 picks
        self.assertEqual((lo[-1]["time"], lo[-1]["distance"]), (13, 10))
        self.assertEqual((op[-1]["time"], op[-1]["distance"]), (11, 8))
        self.assertEqual(sum(1 for s in lo if s["kind"] == "pick"), 3)

    def test_step_kpis_end_at_the_summary_on_generated_stores(self):
        rng = random.Random(1)
        for kind, h, w in (("open", 12, 15), ("aisles", 21, 25), ("random", 20, 20)):
            rows, products = gen.random_store(rng, kind, h, w, 8)
            requested = [pid for pid, _, _ in products]
            code, out, err, _ = gen.run_cli(gen.save(gen.store_text(rows, products, requested)), "--trace")
            self.assertEqual(code, 0, f"{kind}: {err}")
            s = gen.summary(out)
            steps = gen.parse_trace(out)
            for route, dkey, tkey in (("list-order", "list_distance", "list_time"),
                                      ("optimized", "opt_distance", "opt_time")):
                mine = [x for x in steps if x["route"] == route]
                self.assertEqual(len(mine), s[tkey], f"{kind} {route}: one line per step")
                self.assertEqual(mine[-1]["distance"], s[dkey], f"{kind} {route}: distance")
                self.assertEqual(mine[-1]["time"], s[tkey], f"{kind} {route}: time")


if __name__ == "__main__":
    unittest.main()
