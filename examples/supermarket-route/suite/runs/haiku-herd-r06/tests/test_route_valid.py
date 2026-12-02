"""C4: every requested product is picked once, each step moves to a floor neighbour,
and the route ends at the start cell."""
import random
import unittest
from collections import Counter

from tests import gen


class RouteValidityTest(unittest.TestCase):
    def check_store(self, rows, products, requested):
        code, out, err, _ = gen.run_cli(gen.save(gen.store_text(rows, products, requested)), "--trace")
        self.assertEqual(code, 0, err)
        where = {pid: cell for pid, _, cell in products}
        start = gen.start_of(rows)
        for route in ("list-order", "optimized"):
            steps = [s for s in gen.parse_trace(out) if s["route"] == route]
            pos = start
            picked = Counter()
            for s in steps:
                if s["kind"] == "move":
                    cell = (s["r"], s["c"])
                    self.assertEqual(abs(cell[0] - pos[0]) + abs(cell[1] - pos[1]), 1,
                                     f"{route}: step {s['step']} is not a one-cell move")
                    self.assertIn(rows[cell[0]][cell[1]], ".S", f"{route}: step {s['step']} enters a shelf")
                    pos = cell
                else:
                    self.assertEqual((s["r"], s["c"]), pos, f"{route}: pick {s['pid']} not where the walker stands")
                    pr, pc = where[s["pid"]]
                    adjacent = abs(pr - pos[0]) + abs(pc - pos[1]) == 1
                    self.assertTrue((pr, pc) == pos or (adjacent and rows[pr][pc] == "#"),
                                    f"{route}: pick {s['pid']} from a cell that is not next to it")
                    picked[s["pid"]] += 1
            self.assertEqual(pos, start, f"{route}: route does not end at S")
            self.assertEqual(picked, Counter({pid: 1 for pid in requested}), f"{route}: picks")

    def test_generated_stores(self):
        rng = random.Random(5)
        for kind, h, w, n in (("open", 15, 18, 10), ("aisles", 25, 31, 20), ("random", 22, 22, 12)):
            rows, products = gen.random_store(rng, kind, h, w, n)
            requested = [pid for pid, _, _ in products]
            self.check_store(rows, products, requested)

    def test_shelf_items_are_picked_from_an_adjacent_floor_cell(self):
        rows = ["S..#", "....", "####"]
        products = [("101", "bread", (0, 3)), ("102", "milk", (2, 1))]
        self.check_store(rows, products, ["101", "102"])


if __name__ == "__main__":
    unittest.main()
