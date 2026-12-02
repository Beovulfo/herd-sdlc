"""Attack collision: distinct entries that share a name or a position are both counted;
an identity given twice with different data is refused."""

import unittest

from .support import run_cli, write_file


class CollisionTests(unittest.TestCase):
    def test_two_products_with_the_same_name_are_both_served(self):
        text = "GRID\nS...E\nPRODUCTS\n1:milk@0,1\n2:milk@0,3\nLIST\n1:milk\n2:milk\n"
        run = run_cli(write_file(text))
        self.assertEqual(run.returncode, 0, run.stderr)
        picks = [line for line in run.stdout.splitlines() if " pick " in line]
        self.assertEqual(len(picks), 2)
        self.assertTrue(run.stdout.splitlines()[0].startswith("ROUTE optimized: "))
        self.assertIn("1:milk", run.stdout.splitlines()[0])
        self.assertIn("2:milk", run.stdout.splitlines()[0])

    def test_two_products_on_the_same_cell_are_both_served(self):
        text = "GRID\nS...E\nPRODUCTS\n1:milk@0,2\n2:eggs@0,2\nLIST\n1:milk\n2:eggs\n"
        run = run_cli(write_file(text))
        self.assertEqual(run.returncode, 0, run.stderr)
        picks = [line for line in run.stdout.splitlines() if " pick " in line]
        self.assertEqual(len(picks), 2)
        self.assertIn("distance=2 time=7", picks[0])
        self.assertIn("distance=2 time=12", picks[1])

    def test_one_identity_given_twice_with_different_data_is_refused(self):
        text = "GRID\nS...E\nPRODUCTS\n1:milk@0,2\n1:cheese@0,3\nLIST\n1:milk\n"
        run = run_cli(write_file(text))
        self.assertNotEqual(run.returncode, 0)
        self.assertNotIn("Traceback", run.stderr)
        self.assertIn("product id 1", run.stderr)
        self.assertEqual(run.stdout, "")

    def test_one_identity_given_twice_with_the_same_data_is_accepted(self):
        text = "GRID\nS...E\nPRODUCTS\n1:milk@0,2\n1:milk@0,2\nLIST\n1:milk\n"
        run = run_cli(write_file(text))
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
