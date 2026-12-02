import unittest

from routeopt.api import solve

from tests.support import CORRIDOR, ROOT, run_args

SAME_CELL = (
    "MAP\n#######\nS.....E\n#######\n"
    "PRODUCTS\n1:milk:1:4\n2:milk:1:4\n"
    "LIST\n1:milk\n2:milk\n"
)
SAME_NAME_DIFFERENT_CELLS = (
    "MAP\n#######\nS.....E\n#######\n"
    "PRODUCTS\n1:milk:1:2\n2:milk:1:4\n"
    "LIST\n1:milk\n2:milk\n"
)


class CollisionTest(unittest.TestCase):
    def test_contradictory_product_data_is_refused(self):
        result = run_args("tests/data/contradict.txt")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("given twice with different data", result.stderr)

    def test_two_products_sharing_a_cell_are_both_counted(self):
        sol = solve(SAME_CELL)
        self.assertEqual(sorted(sol.order), ["1", "2"])
        self.assertEqual(sol.optimized.picks, 2)
        self.assertEqual(sol.optimized.distance, 6)  # S to the shared cell, then to E
        self.assertEqual(sol.optimized.time, 6 + 2 * 5)

    def test_products_sharing_a_name_are_both_counted(self):
        sol = solve(SAME_NAME_DIFFERENT_CELLS)
        self.assertEqual(sorted(sol.order), ["1", "2"])
        self.assertEqual(sol.optimized.picks, 2)

    def test_identical_repeated_product_line_is_one_product(self):
        text = CORRIDOR.replace("1:milk:1:4\n", "1:milk:1:4\n1:milk:1:4\n")
        sol = solve(text)
        self.assertEqual(sorted(sol.order), ["1", "2", "3"])
        self.assertEqual(sol.optimized.picks, 3)


if __name__ == "__main__":
    unittest.main()
