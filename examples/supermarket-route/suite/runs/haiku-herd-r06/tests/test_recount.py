"""Attack: recount. Every reported number is recomputed from the --trace output with
separate code (positions and steps only, not the planner's numbers)."""
import random
import unittest

from tests import gen


def recount(out, route, start):
    """Rebuild distance and time from the trace lines of one route, starting at S."""
    lines = [line for line in out.splitlines() if line.startswith(f"[{route}]")]
    time = len(lines)
    distance = 0
    previous = start
    for line in lines:
        parts = line.split()
        if parts[3] == "move":
            cell = tuple(int(v) for v in parts[5].strip("()").split(","))
            distance += abs(cell[0] - previous[0]) + abs(cell[1] - previous[1])
            previous = cell
        else:
            cell = tuple(int(v) for v in parts[-3].strip("()").split(","))
            if cell != previous:
                raise AssertionError("pick away from the walker's position: " + line)
    if previous != start:
        raise AssertionError(f"{route} does not end at S")
    return distance, time


class RecountTest(unittest.TestCase):
    def check(self, text, label):
        code, out, err, _ = gen.run_cli(gen.save(text), "--trace")
        self.assertEqual(code, 0, f"{label}: {err}")
        s = gen.summary(out)
        map_rows = text.split("PRODUCTS")[0].splitlines()[1:]  # the MAP section, without its header
        start = gen.start_of(map_rows)
        ld, lt = recount(out, "list-order", start)
        od, ot = recount(out, "optimized", start)
        self.assertEqual((ld, lt), (s["list_distance"], s["list_time"]), label)
        self.assertEqual((od, ot), (s["opt_distance"], s["opt_time"]), label)
        saving = round(100.0 * (lt - ot) / lt, 1)
        self.assertAlmostEqual(saving, s["saving"], places=1, msg=label)
        self.assertLessEqual(ot, lt, label)

    def test_corner_example(self):
        self.check("MAP\nS..\n...\n...\nPRODUCTS\n101:bread@0,2\n102:milk@2,0\n103:eggs@0,1\n"
                   "LIST\n101:bread\n102:milk\n103:eggs\n", "corner")

    def test_shared_cell_collision_store(self):
        self.check("MAP\nS..\n...\nPRODUCTS\n101:bread@0,2\n102:bread@0,2\nLIST\n101:bread\n102:bread\n",
                   "collision")

    def test_generated_stores(self):
        rng = random.Random(11)
        for kind, h, w in (("open", 14, 14), ("aisles", 31, 31), ("random", 25, 25)):
            rows, products = gen.random_store(rng, kind, h, w, 12)
            text = gen.store_text(rows, products, [pid for pid, _, _ in products])
            self.check(text, kind)


if __name__ == "__main__":
    unittest.main()
