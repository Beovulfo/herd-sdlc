"""Attack collision: distinct entries that share a name, value or position are each counted;
input that contradicts itself is refused."""
import os
import tempfile
import unittest

from tests.support import ROOT, parse_trace, run_cli, write_list, write_map, write_text

CORRIDOR = ["#######", "#.....#", "#######"]


class CollisionTests(unittest.TestCase):
    def test_two_products_on_the_same_cell_are_both_picked(self):
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, CORRIDOR, (1, 1), [("A", "apples", (1, 3)), ("B", "bread", (1, 3))])
            lst = write_list(folder, [("A", None), ("B", None)])
            out = run_cli("simulate", "--map", m, "--list", lst)
            self.assertEqual(out.returncode, 0, out.stderr)
            steps, kpi = parse_trace(out.stdout)
            picked = sorted(s["id"] for s in steps if s["kind"] == "pick")
            self.assertEqual(picked, ["A", "B"])

    def test_distinct_ids_with_the_same_name_are_both_counted(self):
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, CORRIDOR, (1, 1), [("A", "milk", (1, 2)), ("B", "milk", (1, 4))])
            lst = write_list(folder, [("A", None), ("B", None)])
            out = run_cli("simulate", "--map", m, "--list", lst)
            self.assertEqual(out.returncode, 0, out.stderr)
            steps, _ = parse_trace(out.stdout)
            self.assertEqual(sorted(s["id"] for s in steps if s["kind"] == "pick"), ["A", "B"])

    def test_same_id_with_different_data_is_refused(self):
        done = run_cli("compare", "--map", os.path.join(ROOT, "tests", "fixtures", "dup_map.json"),
                       "--list", os.path.join(ROOT, "tests", "fixtures", "dup_list.txt"))
        self.assertTrue(1 <= done.returncode <= 125)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn("A", done.stderr)

    def test_duplicate_ids_in_the_list_are_picked_once(self):
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, CORRIDOR, (1, 1), [("A", "apples", (1, 3))])
            lst = write_text(folder, "dup.txt", "A:apples\nA:apples\n")
            out = run_cli("simulate", "--map", m, "--list", lst)
            self.assertEqual(out.returncode, 0, out.stderr)
            steps, _ = parse_trace(out.stdout)
            self.assertEqual(len([s for s in steps if s["kind"] == "pick"]), 1)


if __name__ == "__main__":
    unittest.main()
