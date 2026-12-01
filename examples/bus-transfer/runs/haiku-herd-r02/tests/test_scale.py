"""C2: CLI wall time under 10 s (load plus query) on a 5000-stop, 600-route network."""
import json
import os
import random
import shutil
import tempfile
import time
import unittest

from tests.test_support import PLANNER, gen_scale, run_cli


class ScaleNetwork(unittest.TestCase):
    def test_cli_under_ten_seconds_on_big_network(self):
        rng = random.Random(7)
        raw = gen_scale(rng)
        folder = tempfile.mkdtemp(prefix="planner-scale-")
        try:
            path = os.path.join(folder, "big.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(raw, handle)
            ids = [s["id"] for s in raw["stops"]]
            slowest = 0.0
            for _ in range(20):
                start, dest = rng.choice(ids), rng.choice(ids)
                dep = f"{rng.randint(5, 21):02d}:{rng.randint(0, 59):02d}"
                began = time.monotonic()
                proc = run_cli([path, start, dest, dep])
                elapsed = time.monotonic() - began
                slowest = max(slowest, elapsed)
                self.assertIn(proc.returncode, (0, 3), proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertLess(elapsed, 10.0, f"{start} -> {dest} at {dep} took {elapsed:.1f} s")
            self.assertTrue(os.path.exists(PLANNER))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
