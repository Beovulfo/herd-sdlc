import os
import unittest

from routeopt.mapio import parse_list_lines, parse_map, resolve_list
from routeopt.sim import compare, simulate
from tests.helpers import DATA, run_cli


class CollisionTests(unittest.TestCase):
    def test_same_id_with_different_data_is_refused(self):
        r = run_cli("summary", os.path.join(DATA, "dup_id.map"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already used with different data", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_two_products_on_one_cell_are_both_picked_and_counted(self):
        text = "[grid]\n#####\n#S..#\n#####\n[products]\nA:Milk @ 1,2\nB:Eggs @ 1,2\n"
        store = parse_map(text)
        products = resolve_list(parse_list_lines("A\nB"), store)
        planner, listed, optimized, kl, ko = compare(store, products)
        events = list(simulate(planner, optimized))
        picks = [e for e in events if e.event.startswith("pick ")]
        self.assertEqual(sorted(e.event for e in picks), ["pick A", "pick B"])
        self.assertEqual(kl.picks, 2)
        self.assertEqual({(e.row, e.col) for e in picks}, {(1, 2)})


if __name__ == "__main__":
    unittest.main()
