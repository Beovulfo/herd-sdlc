"""Attack one-bad-part: an unrequested unreachable entry is skipped without changing the answer;
a requested broken or unreachable entry fails clearly, with a non-zero exit."""
import os
import tempfile
import unittest

from tests.helpers import ROOT, run_cli, write

WALLED = "[map]\nS..E\n####\n....\n[products]\n1:milk@0,1\n2:eggs@2,1\n[list]\n1:milk\n"
WITHOUT = "[map]\nS..E\n####\n....\n[products]\n1:milk@0,1\n[list]\n1:milk\n"


class OneBadPartTests(unittest.TestCase):
    def test_unrequested_unreachable_product_does_not_change_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            with_bad = run_cli("solve", write(tmp, "a.txt", WALLED))
            without = run_cli("solve", write(tmp, "b.txt", WITHOUT))
        self.assertEqual(with_bad.returncode, 0, with_bad.stderr)
        self.assertEqual(without.returncode, 0, without.stderr)
        self.assertEqual(with_bad.stdout, without.stdout)
        self.assertEqual(with_bad.stderr, "")

    def test_requested_unreachable_product_is_refused_by_name(self):
        text = WALLED.replace("[list]\n1:milk\n", "[list]\n1:milk\n2:eggs\n")
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_cli("solve", write(tmp, "c.txt", text))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("product 2", proc.stderr)
        self.assertIn("cannot be reached", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_unreachable_fixture_is_refused(self):
        proc = run_cli("solve", os.path.join(str(ROOT), "tests", "fixtures", "unreachable.txt"))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("cannot be reached", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)


if __name__ == "__main__":
    unittest.main()
