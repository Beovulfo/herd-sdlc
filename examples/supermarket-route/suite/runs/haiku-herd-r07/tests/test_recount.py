"""Attack: recount. Every reported number is recomputed from the STEP trace with separate code."""
import random
import os
import tempfile
import unittest
from collections import deque

from . import support as s

STEP = r"^STEP (\d+) kind=(move|pick) pos=(\d+),(\d+)(?: id=(\S+))? distance=(\d+) time=(\d+)$"


def _recount(text, out):
    """Parse the CLI output and recheck each route independently. Returns per-route (time, distance)."""
    import re
    rows = s.parse_rows(text)
    prods = s.parse_products(text)
    walk = {(r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch in s.WALK}
    results, route, cur, dist, time, steps = {}, None, None, 0, 0, 0
    for line in out.splitlines():
        if line.startswith("ROUTE "):
            route = line.split()[1]
            cur, dist, time, steps = s.station(rows), 0, 0, 0
            continue
        if line.startswith("KPI "):
            kv = dict(p.split("=") for p in line.split()[2:])
            results[line.split()[1].split("=")[1]] = (int(kv["time_to_prepare"]), int(kv["distance"]))
            continue
        m = re.match(STEP, line)
        if not m:
            continue
        steps += 1
        cell = (int(m.group(3)), int(m.group(4)))
        assert cell in walk, "step onto a non-walkable cell %r" % (cell,)
        adjacent = abs(cell[0] - cur[0]) + abs(cell[1] - cur[1])
        if m.group(2) == "move":
            assert adjacent == 1, "move is not one cell at step %d" % steps
            dist += 1
            time += 1
        else:
            assert adjacent == 0, "pick is not at the current cell at step %d" % steps
            pid = m.group(5)
            name, pr, pc = prods[pid]
            assert abs(pr - cell[0]) + abs(pc - cell[1]) == 1, "pick %s not beside its shelf" % pid
            time += 5
        assert int(m.group(6)) == dist, "distance field wrong at step %d" % steps
        assert int(m.group(7)) == time, "time field wrong at step %d" % steps
        cur = cell
    return results


class RecountTests(unittest.TestCase):

    def _check(self, map_path, list_path):
        text = open(map_path, encoding="utf-8").read()
        code, out, err = s.run_cli("--map", map_path, "--list", list_path)
        self.assertEqual(code, 0, err)
        results = _recount(text, out)
        kpis = {line.split()[1].split("=")[1]: line for line in out.splitlines() if line.startswith("KPI ")}
        self.assertEqual(set(results), {"optimized", "baseline"})
        for name, (time, distance) in results.items():
            self.assertIn("time_to_prepare=%d distance=%d" % (time, distance), kpis[name])

    def test_hand_case(self):
        self._check(s.fixture("hand", "map.txt"), s.fixture("hand", "list.txt"))

    def test_fixtures(self):
        for name in ("small", "aisles", "big"):
            self._check(s.fixture(name, "map.txt"), s.fixture(name, "list.txt"))

    def test_collision_input(self):
        text = open(s.fixture("hand", "map.txt"), encoding="utf-8").read().replace(
            "3:Salt @ 0,3", "3:Salt @ 0,3\n5:Bread @ 2,2")
        handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        handle.write(text)
        handle.close()
        lst = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        lst.write("1:Milk\n5:Bread\n2:Eggs\n")
        lst.close()
        try:
            self._check(handle.name, lst.name)
        finally:
            os.unlink(handle.name)
            os.unlink(lst.name)

    def test_generated_maps(self):
        for seed in (1, 2):
            rng = random.Random(seed)
            grid, products = s.aisle_map(15, 22, 12, rng)
            text = s.map_text(grid, products)
            lst = "\n".join(s.shuffled_list(products, 10, rng)) + "\n"
            handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
            handle.write(text)
            handle.close()
            lh = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
            lh.write(lst)
            lh.close()
            try:
                self._check(handle.name, lh.name)
            finally:
                os.unlink(handle.name)
                os.unlink(lh.name)


if __name__ == "__main__":
    unittest.main()
