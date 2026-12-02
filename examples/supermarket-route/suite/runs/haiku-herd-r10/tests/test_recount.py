"""Recount: distance and time reported by simulate are recomputed from the step trace with
separate code, on generated maps and the collision map."""

import os
import random
import tempfile
import json
import unittest

from routeopt.layouts import make_store_data
from routeopt.store import parse_map
from tests.helpers import DATA, cli

PICK_SECONDS = 5.0


def parse_trace(stdout):
    routes = {}
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and "step=" in parts[1]:
            routes.setdefault(parts[0], []).append(parts)
    return routes


def field(parts, key):
    for p in parts:
        if p.startswith(key + "="):
            return p.split("=", 1)[1]
    raise KeyError(key)


def recount_and_check(test, stdout):
    summaries = {}
    for line in stdout.splitlines():
        if line.startswith("optimized:") or line.startswith("list-order:"):
            name, rest = line.split(":", 1)
            summaries[name] = {k: v for k, v in (p.split("=") for p in rest.split())}
    for route, steps in parse_trace(stdout).items():
        moves = picks = 0
        for parts in steps:
            if parts[2] == "move":
                moves += 1
            else:
                picks += 1
            test.assertEqual(int(field(parts, "distance")), moves, parts)
            test.assertAlmostEqual(float(field(parts, "time")), moves + picks * PICK_SECONDS, places=2, msg=str(parts))
        test.assertEqual(int(summaries[route]["distance"]), moves)
        test.assertAlmostEqual(float(summaries[route]["time"]), moves + picks * PICK_SECONDS, places=2)


class RecountTest(unittest.TestCase):
    def test_generated_maps(self):
        with tempfile.TemporaryDirectory() as tmp:
            for seed in range(4):
                rng = random.Random(seed)
                data = make_store_data(["aisles", "open", "ring", "random"][seed], 20, 14, 40, rng)
                store = parse_map(data)
                ids = rng.sample(sorted(store.pick), 7)
                path = os.path.join(tmp, f"m{seed}.json")
                with open(path, "w", encoding="utf-8") as h:
                    json.dump(data, h)
                result = cli("simulate", "--map", path, "--items", ",".join(ids))
                self.assertEqual(result.returncode, 0, result.stderr)
                recount_and_check(self, result.stdout)

    def test_collision_map(self):
        data = {"grid": ["....."], "start": [0, 0],
                "products": [{"id": "1", "name": "milk", "x": 3, "y": 0},
                             {"id": "2", "name": "eggs", "x": 3, "y": 0}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "c.json")
            with open(path, "w", encoding="utf-8") as h:
                json.dump(data, h)
            result = cli("simulate", "--map", path, "--items", "1:milk,2:eggs")
        self.assertEqual(result.returncode, 0, result.stderr)
        recount_and_check(self, result.stdout)


if __name__ == "__main__":
    unittest.main()
