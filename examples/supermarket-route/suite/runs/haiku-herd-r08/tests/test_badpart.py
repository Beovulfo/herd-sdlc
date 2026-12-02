"""Attack one-bad-part: an unreachable product the customer did not ask for is skipped and
cannot change the answer; a requested unreachable product fails with a clear message."""

import unittest

from .support import run_cli, write_file

# Row 2 is shelves with no walkable neighbour, so a product there is unreachable.
MAP = "GRID\nS...E\n#####\n#####\nPRODUCTS\n1:milk@0,2\n{extra}LIST\n1:milk\n"


class BadPartTests(unittest.TestCase):
    def test_unrequested_unreachable_product_is_skipped_and_answer_unchanged(self):
        clean = write_file(MAP.format(extra=""))
        broken = write_file(MAP.format(extra="2:eggs@2,0\n"))
        clean_run = run_cli(clean)
        broken_run = run_cli(broken)
        self.assertEqual(clean_run.returncode, 0, clean_run.stderr)
        self.assertEqual(broken_run.returncode, 0, broken_run.stderr)
        self.assertEqual(broken_run.stderr, "")
        self.assertEqual(broken_run.stdout, clean_run.stdout)

    def test_requested_unreachable_product_fails_with_its_id(self):
        text = MAP.format(extra="2:eggs@2,0\n").replace("LIST\n1:milk\n", "LIST\n1:milk\n2:eggs\n")
        run = run_cli(write_file(text))
        self.assertNotEqual(run.returncode, 0)
        self.assertNotIn("Traceback", run.stderr)
        self.assertIn("requested product 2:eggs", run.stderr)
        self.assertEqual(run.stdout, "")

    def test_a_warning_never_replaces_a_refusal(self):
        text = "GRID\nS#.E\nPRODUCTS\n1:milk@0,2\nLIST\n1:milk\n"
        run = run_cli(write_file(text))
        self.assertNotEqual(run.returncode, 0)


if __name__ == "__main__":
    unittest.main()
