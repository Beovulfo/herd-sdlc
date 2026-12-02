"""Attack collision: distinct entries that share a name or a cell both count; self-contradicting input is refused."""
import os
import tempfile
import unittest

from tests.helpers import ROOT, run_cli, write


class CollisionTests(unittest.TestCase):
    def test_same_name_different_ids_both_counted(self):
        text = "[map]\nS...E\n[products]\n1:milk@0,1\n2:milk@0,3\n[list]\n1:milk\n2:milk\n"
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_cli("solve", write(tmp, "m.txt", text))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("list-order=1,2\n", proc.stdout)
        optimized = [line for line in proc.stdout.splitlines() if line.startswith("optimized-order=")]
        self.assertEqual(len(optimized), 1)
        self.assertEqual(sorted(optimized[0].split("=", 1)[1].split(",")), ["1", "2"])

    def test_same_cell_different_ids_both_counted(self):
        text = "[map]\nS...E\n[products]\n1:milk@0,2\n2:eggs@0,2\n[list]\n1:milk\n2:eggs\n"
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_cli("route", write(tmp, "m.txt", text))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("order=", proc.stdout)
        order = proc.stdout.splitlines()[0].split("=", 1)[1].split(",")
        self.assertEqual(sorted(order), ["1", "2"])

    def test_identical_duplicate_entries_are_collapsed(self):
        text = "[map]\nS...E\n[products]\n1:milk@0,1\n1:milk@0,1\n[list]\n1:milk\n1:milk\n"
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_cli("solve", write(tmp, "m.txt", text))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("list-order=1\n", proc.stdout)

    def test_same_id_with_different_data_is_refused(self):
        text = "[map]\nS...E\n[products]\n1:milk@0,1\n1:milk@0,3\n[list]\n1:milk\n"
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_cli("solve", write(tmp, "m.txt", text))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("given twice", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_contradicting_fixture_is_refused(self):
        proc = run_cli("solve", os.path.join(str(ROOT), "tests", "fixtures", "contradict.txt"))
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(proc.stdout, "")


if __name__ == "__main__":
    unittest.main()
