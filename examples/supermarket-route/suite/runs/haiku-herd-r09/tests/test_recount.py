import os
import unittest

from routeopt.gen import generate
from tests.helpers import DATA, parse_trace, run_cli, write_tmp


def recount(events, pick_time=5.0, speed=1.0):
    moves = sum(1 for e in events if e["event"] == "move")
    picks = [e for e in events if e["event"].startswith("pick ")]
    distance = float(moves)          # 1 m per cell moved
    time = moves / speed + len(picks) * pick_time
    return distance, time, [e["event"][5:] for e in picks], picks


class RecountTests(unittest.TestCase):
    def _check(self, map_path, requested, route):
        r = run_cli("simulate", map_path, "--route", route)
        self.assertEqual(r.returncode, 0, r.stderr)
        events = parse_trace(r.stdout)
        distance, time, pids, picks = recount(events)
        last = events[-1]
        self.assertEqual(last["event"], "done")
        self.assertAlmostEqual(last["distance"], distance, places=1)
        self.assertAlmostEqual(last["t"], time, places=1)
        self.assertEqual(sorted(pids), sorted(requested))
        # the picker stands on the product's cell or on an adjacent floor cell of it
        from routeopt.mapio import load_store
        store = load_store(map_path)
        for e in picks:
            p = store.products[e["event"][5:]]
            self.assertLessEqual(abs(e["row"] - p.row) + abs(e["col"] - p.col), 1)

    def test_corridor_both_routes(self):
        path = os.path.join(DATA, "corridor.map")
        self._check(path, ["1", "2", "3"], "list")
        self._check(path, ["1", "2", "3"], "optimized")

    def test_generated_map(self):
        text, requested = generate("grid", 25, 35, 40, 11, n_requested=20)
        path = write_tmp(text)
        try:
            # --list is the map's [list] section here
            self._check(path, requested, "optimized")
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
