"""C4: a 300x300 store with 2000 products and a 50-item list optimizes within 20 seconds
to a valid complete route (checked through the CLI)."""

import json
import os
import random
import tempfile
import time
import unittest

from routeopt.layouts import make_store_data
from tests.helpers import cli


class ScaleTest(unittest.TestCase):
    def test_big_store_within_twenty_seconds(self):
        rng = random.Random(3)
        data = make_store_data("aisles", 300, 300, 2000, rng)
        ids = [p["id"] for p in rng.sample(data["products"], 50)]
        with tempfile.TemporaryDirectory() as tmp:
            map_path = os.path.join(tmp, "map.json")
            list_path = os.path.join(tmp, "list.txt")
            with open(map_path, "w", encoding="utf-8") as h:
                json.dump(data, h)
            with open(list_path, "w", encoding="utf-8") as h:
                h.write("\n".join(ids))
            began = time.perf_counter()
            result = cli("optimize", "--map", map_path, "--list", list_path)
            elapsed = time.perf_counter() - began
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(elapsed, 20.0, f"took {elapsed:.1f}s")
        stops = [l for l in result.stdout.splitlines() if l.startswith("stop ")]
        self.assertEqual(len(stops), 50)
        stop_ids = [l.split("id=")[1].split()[0] for l in stops]
        self.assertEqual(sorted(stop_ids), sorted(ids))


if __name__ == "__main__":
    unittest.main()
