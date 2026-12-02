import unittest

from routeopt.api import solve
from routeopt.model import RouteError

from tests.support import run_args

# Cake sits on a wall cell with no floor beside it (row 3 is all wall).
WALLED = "MAP\n#####\nS...E\n#####\n#####\nPRODUCTS\n1:milk:1:2\n9:cake:3:2\nLIST\n1:milk\n"


class OneBadPartTest(unittest.TestCase):
    def test_requested_unreachable_product_is_refused(self):
        result = run_args("tests/data/unreachable.txt")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("cannot be reached from S", result.stderr)

    def test_unrequested_broken_product_cannot_change_the_answer(self):
        with_cake = solve(WALLED)
        without_cake = solve(WALLED.replace("9:cake:3:2\n", ""))
        self.assertEqual(with_cake.order, without_cake.order)
        self.assertEqual(with_cake.optimized, without_cake.optimized)
        self.assertEqual(with_cake.baseline, without_cake.baseline)

    def test_requested_product_with_no_floor_beside_it_is_refused(self):
        with self.assertRaises(RouteError) as caught:
            solve(WALLED.replace("LIST\n1:milk\n", "LIST\n1:milk\n9:cake\n"))
        self.assertIn("no floor cell beside it", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
