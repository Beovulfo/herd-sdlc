"""C3: one trace record per step, with running distance-covered and time-to-prepare-basket."""
import random
import unittest

from routeopt.model import parse_list, parse_store
from routeopt.planner import Problem, best_order
from routeopt.simulate import iter_steps, run
from tests.helpers import map_text, random_store

TINY = """[map]
S.....E
[products]
1:milk@0,5
2:eggs@0,2
[list]
1:milk
2:eggs
"""


class SimulateTests(unittest.TestCase):
    def test_tiny_case_kpis(self):
        store = parse_store(TINY)
        problem = Problem(store, parse_list(TINY, store))
        records, summary = run(problem, best_order(problem))
        self.assertEqual(summary["distance_covered"], 6)
        self.assertEqual(summary["time_to_prepare_basket"], 10)

    def test_running_totals_are_consistent(self):
        rng = random.Random(5)
        rows, products = random_store(rng, 20, 20, 10)
        store = parse_store(map_text(rows, products))
        ids = [pid for pid, _, _, _ in products]
        problem = Problem(store, ids)
        records = list(iter_steps(problem, best_order(problem)))
        distance = 0
        elapsed = 0.0
        for number, rec in enumerate(records, 1):
            self.assertEqual(rec["step"], number)
            self.assertIn("distance_covered", rec)
            self.assertIn("time_to_prepare_basket", rec)
            if rec["action"] == "move":
                distance += 1
                elapsed += 1.0
            elif rec["action"] == "pick":
                elapsed += 2.0
            self.assertEqual(rec["distance_covered"], distance)
            self.assertEqual(rec["time_to_prepare_basket"], elapsed)
        self.assertEqual(records[-1]["action"], "exit")
        self.assertEqual(records[-1]["time_to_prepare_basket"], elapsed)

    def test_one_pick_record_per_requested_product(self):
        rng = random.Random(9)
        rows, products = random_store(rng, 15, 15, 8)
        store = parse_store(map_text(rows, products))
        ids = [pid for pid, _, _, _ in products]
        problem = Problem(store, ids)
        records = list(iter_steps(problem, best_order(problem)))
        picks = [rec["product"] for rec in records if rec["action"] == "pick"]
        self.assertEqual(sorted(picks), sorted(ids))


if __name__ == "__main__":
    unittest.main()
