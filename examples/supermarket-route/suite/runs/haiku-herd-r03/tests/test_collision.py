"""Attack: collision. Distinct entries sharing a name, value or position all count;
input that contradicts itself (one id, two different records) is refused."""
import os
import subprocess
import sys
import unittest

from routeopt.sim import simulate
from routeopt.store import RouteError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DUP_ID = os.path.join(ROOT, "tests", "fixtures", "dup_id_map.txt")
HAND_LIST_F = os.path.join(ROOT, "tests", "fixtures", "hand_list.txt")

# Two different products, same short name, same shelf cell: both must be picked.
SAME_NAME_SAME_CELL = """GRID
#######
S.....E
#######
PRODUCTS
P1|milk|5|0
P2|milk|5|0
"""


class CollisionTests(unittest.TestCase):
    def test_same_name_same_cell_both_counted(self):
        steps, summ = simulate(SAME_NAME_SAME_CELL, "P1:milk\nP2:milk\n")
        picks = [s for s in steps if " pick " in s]
        self.assertEqual(len(picks), 2)
        joined = " ".join(picks)
        self.assertIn("pick P1 milk", joined)
        self.assertIn("pick P2 milk", joined)

    def test_identical_repeat_in_list_collapses(self):
        steps, _ = simulate(SAME_NAME_SAME_CELL, "P1:milk\nP1:milk\nP1\n")
        self.assertEqual(sum(1 for s in steps if " pick " in s), 1)

    def test_identical_repeat_in_map_accepted_once(self):
        text = SAME_NAME_SAME_CELL.replace("P2|milk|5|0", "P1|milk|5|0")
        steps, _ = simulate(text, "P1\n")
        self.assertEqual(sum(1 for s in steps if " pick " in s), 1)

    def test_same_id_different_data_refused(self):
        with open(DUP_ID, encoding="utf-8") as f:
            text = f.read()
        from routeopt.gen import HAND_LIST
        with self.assertRaises(RouteError):
            simulate(text, HAND_LIST)

    def test_refuses_on_cli(self):
        proc = subprocess.run([sys.executable, "-m", "routeopt", "summary",
                               "--map", DUP_ID, "--list", HAND_LIST_F],
                              cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("error:", proc.stderr)


if __name__ == "__main__":
    unittest.main()
