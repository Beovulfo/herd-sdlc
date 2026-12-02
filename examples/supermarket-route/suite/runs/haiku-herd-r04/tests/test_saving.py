"""C3: optimized route saves more than 30% of time against the list-order route.

Measured on the demo store (seed 1) and on 20 seeded multi-aisle stores (seeds 1..20).
The baseline is the list in the order the customer gave it.
"""

import unittest

from routeopt import solve_text
from routeopt.gen import multi_aisle
from tests.support import run_cli
import os
import tempfile


def saving(map_text, list_text):
    _, list_end, opt_end = solve_text(map_text, list_text)
    return (list_end["time_s"] - opt_end["time_s"]) / list_end["time_s"], list_end, opt_end


class Saving(unittest.TestCase):
    def test_demo_store_saves_over_30_percent(self):
        m, lst = multi_aisle(1)
        s, list_end, opt_end = saving(m, lst)
        self.assertGreater(s, 0.30, f"saving {s:.3f}")

    def test_twenty_seeded_stores_save_over_30_percent(self):
        for seed in range(1, 21):
            m, lst = multi_aisle(seed)
            s, _, _ = saving(m, lst)
            self.assertGreater(s, 0.30, f"seed {seed}: saving {s:.3f}")

    def test_printed_percent_matches_recount(self):
        m, lst = multi_aisle(1)
        fd, mp = tempfile.mkstemp(suffix=".map")
        with os.fdopen(fd, "w") as f:
            f.write(m)
        fd, lp = tempfile.mkstemp(suffix=".list")
        with os.fdopen(fd, "w") as f:
            f.write(lst)
        try:
            res = run_cli(mp, lp, "--summary")
        finally:
            os.remove(mp)
            os.remove(lp)
        self.assertEqual(res.returncode, 0, res.stderr)
        printed = float(res.stdout.strip().split("\n")[2].split(": ")[1].rstrip("%"))
        s, _, _ = saving(m, lst)
        self.assertAlmostEqual(printed, round(s * 100, 1), places=6)


if __name__ == "__main__":
    unittest.main()
