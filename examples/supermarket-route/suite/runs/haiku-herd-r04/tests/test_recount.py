"""Attack recount: every reported number recomputed from the printed events, with separate code."""

import os
import tempfile
import unittest

from routeopt.gen import multi_aisle
from tests.support import FIXTURES, events_of, parse_grid, run_cli


def recount(steps, route, walk, start, step_s, pick_s):
    mine = [e for e in steps if e["route"] == route]
    cur = start
    moves = picks = 0
    for e in mine:
        if e["event"] == "move":
            new = tuple(e["position"])
            assert walk[new]
            assert abs(new[0] - cur[0]) + abs(new[1] - cur[1]) == 1
            cur = new
            moves += 1
        elif e["event"] == "pick":
            picks += 1
    assert tuple(mine[-1]["position"]) == start
    return moves, moves * step_s + picks * pick_s


class Recount(unittest.TestCase):
    def check_inputs(self, map_text, list_text, map_path, list_path):
        walk, rows, cols, start, products = parse_grid(map_text)
        res = run_cli(map_path, list_path)
        self.assertEqual(res.returncode, 0, res.stderr)
        steps, summary = events_of(res.stdout)
        totals = {}
        for route in ("list-order", "optimized"):
            dist, time_s = recount(steps, route, walk, start, 1.0, 5.0)
            end = [e for e in steps if e["route"] == route and e["event"] == "end"][0]
            self.assertEqual(end["distance"], dist)
            self.assertAlmostEqual(end["time_s"], time_s)
            totals[route] = (dist, time_s)
        self.assertEqual(summary[0], f"list-order: distance={totals['list-order'][0]} time={totals['list-order'][1]:.1f}")
        self.assertEqual(summary[1], f"optimized: distance={totals['optimized'][0]} time={totals['optimized'][1]:.1f}")
        lt, ot = totals["list-order"][1], totals["optimized"][1]
        self.assertEqual(summary[2], f"saving: {(lt - ot) / lt * 100:.1f}%")

    def run_on(self, map_text, list_text):
        with tempfile.TemporaryDirectory() as tmp:
            mp = os.path.join(tmp, "r.map")
            lp = os.path.join(tmp, "r.list")
            with open(mp, "w") as f:
                f.write(map_text)
            with open(lp, "w") as f:
                f.write(list_text)
            self.check_inputs(map_text, list_text, mp, lp)

    def test_hand_case(self):
        with open(FIXTURES + "/tiny.map") as f:
            m = f.read()
        self.run_on(m, "B7:bread\nA1:apple\nC3:cheese\n")

    def test_generated_store(self):
        m, lst = multi_aisle(2)
        self.run_on(m, lst)

    def test_collision_input(self):
        self.run_on("#S...#\n---\nP1:apple:0,2\nP2:pear:0,2\n", "P1:apple\nP2:pear\n")


if __name__ == "__main__":
    unittest.main()
