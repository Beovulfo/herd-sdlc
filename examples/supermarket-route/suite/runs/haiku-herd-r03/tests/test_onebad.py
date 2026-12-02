"""Attack: one-bad-part. An unrequested unreachable product is skipped without changing
any answer; a requested unreachable product fails clearly and names the product."""
import os
import subprocess
import sys
import unittest

from routeopt.sim import simulate
from routeopt.store import RouteError
from routeopt.gen import HAND_MAP, HAND_LIST

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Row 3 holds a pocket cell (1,3) walled off from S. Product P2 sits there.
POCKET_MAP = """GRID
#####
S...E
#####
#.###
#####
PRODUCTS
P1|milk|2|1
P2|bread|1|3
"""


class OneBadPartTests(unittest.TestCase):
    def test_unrequested_unreachable_product_is_skipped(self):
        without = POCKET_MAP.replace("P2|bread|1|3\n", "")
        a = simulate(POCKET_MAP, "P1:milk\n")
        b = simulate(without, "P1:milk\n")
        self.assertEqual(a, b)

    def test_requested_unreachable_product_fails_and_names_it(self):
        with self.assertRaises(RouteError) as cm:
            simulate(POCKET_MAP, "P1:milk\nP2:bread\n")
        self.assertIn("P2", str(cm.exception))

    def test_requested_unreachable_product_refused_on_cli(self):
        import tempfile
        d = tempfile.mkdtemp()
        mp = os.path.join(d, "m.txt")
        lp = os.path.join(d, "l.txt")
        with open(mp, "w", encoding="utf-8") as f:
            f.write(POCKET_MAP)
        with open(lp, "w", encoding="utf-8") as f:
            f.write("P1:milk\nP2:bread\n")
        proc = subprocess.run([sys.executable, "-m", "routeopt", "summary", "--map", mp, "--list", lp],
                              cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("P2", proc.stderr)

    def test_hand_case_unaffected_by_unrequested_extra_product(self):
        extra = HAND_MAP.replace("P3|eggs|3|0", "P3|eggs|3|0\nP9|ghost|2|0")
        self.assertEqual(simulate(HAND_MAP, HAND_LIST), simulate(extra, HAND_LIST))


if __name__ == "__main__":
    unittest.main()
