"""Attack collision: distinct entries that share a name, value or position each count;
one identity given twice with different data is refused."""

import os
import tempfile
import unittest

from tests.support import FIXTURES, events_of, run_cli


def run(map_text, list_text, *extra):
    with tempfile.TemporaryDirectory() as tmp:
        mp = os.path.join(tmp, "c.map")
        lp = os.path.join(tmp, "c.list")
        with open(mp, "w") as f:
            f.write(map_text)
        with open(lp, "w") as f:
            f.write(list_text)
        return run_cli(mp, lp, *extra)


class Collision(unittest.TestCase):
    def test_two_products_on_one_cell_both_count(self):
        res = run("#S...#\n---\nP1:apple:0,2\nP2:pear:0,2\n", "P1:apple\nP2:pear\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        steps, _ = events_of(res.stdout)
        picks = [e for e in steps if e["route"] == "optimized" and e["event"] == "pick"]
        self.assertEqual(len(picks), 2)

    def test_two_products_with_the_same_short_name_both_count(self):
        res = run("#S....#\n---\nP1:apple:0,2\nP2:apple:0,5\n", "P1:apple\nP2:apple\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        steps, _ = events_of(res.stdout)
        picks = [e["item"] for e in steps if e["route"] == "list-order" and e["event"] == "pick"]
        self.assertEqual(picks, ["P1", "P2"])

    def test_same_id_listed_twice_is_picked_twice(self):
        res = run("#S....#\n---\nP1:apple:0,2\n", "P1:apple\nP1:apple\n")
        self.assertEqual(res.returncode, 0, res.stderr)
        steps, _ = events_of(res.stdout)
        picks = [e for e in steps if e["route"] == "list-order" and e["event"] == "pick"]
        self.assertEqual(len(picks), 2)

    def test_same_id_with_different_data_is_refused(self):
        res = run("#S....#\n---\nP1:apple:0,2\nP1:pear:0,5\n", "P1:apple\n")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("P1", res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    def test_contradicting_map_file_is_refused_by_cli(self):
        res = run_cli(FIXTURES + "/dup_id.map", FIXTURES + "/one.list")
        self.assertNotEqual(res.returncode, 0)
        self.assertNotIn("Traceback", res.stderr)

    def test_refuses_contradictory_input(self):
        res = run_cli(FIXTURES + "/dup_id.map", FIXTURES + "/one.list")
        self.assertTrue(1 < res.returncode <= 125)
        self.assertTrue(res.stderr.strip())
        self.assertNotIn("Traceback", res.stderr)


if __name__ == "__main__":
    unittest.main()
