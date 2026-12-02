"""Attack one-bad-part: a requested entry that is broken or unreachable fails the run with a
clear message; an unrequested broken entry does not change the requested answer."""
import os
import random
import tempfile
import unittest

from tests.support import ROOT, make_grid, parse_compare, pick_start, place_products, run_cli, write_list, write_map

class OneBadPartTests(unittest.TestCase):
    def test_requested_unreachable_product_fails_the_whole_run(self):
        done = run_cli("compare", "--map", os.path.join(ROOT, "tests", "fixtures", "walled_map.json"),
                       "--list", os.path.join(ROOT, "tests", "fixtures", "walled_list.txt"))
        self.assertTrue(1 <= done.returncode <= 125)
        self.assertNotIn("Traceback", done.stderr)
        self.assertEqual(done.stdout, "")

    def test_unrequested_walled_off_product_does_not_change_the_answer(self):
        rng = random.Random(31)
        for trial in range(8):
            grid = [list(row) for row in make_grid(rng, "open", 7, 9)]
            grid[0][1] = "#"  # cell (0, 0) is now walled in: unreachable from anywhere
            grid[1][0] = "#"
            grid = ["".join(row) for row in grid]
            start = (3, 4)
            products = place_products(rng, grid, start, 4, shelves=False)
            with tempfile.TemporaryDirectory() as folder:
                plain = write_map(folder, grid, start, products)
                lst = write_list(folder, [(i, n) for i, n, _ in products])
                base = run_cli("compare", "--map", plain, "--list", lst)
                self.assertEqual(base.returncode, 0, base.stderr)
                extra = write_map(folder, grid, start, products + [("X1", "extra", (0, 0))], name="extra.json")
                with_extra = run_cli("compare", "--map", extra, "--list", lst)
                self.assertEqual(with_extra.returncode, 0, with_extra.stderr)
                self.assertEqual(parse_compare(base.stdout), parse_compare(with_extra.stdout), f"trial {trial}")

    def test_requested_broken_entry_on_a_shelf_with_no_open_side_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            grid = ["#####", "#.#.#", "#####"]
            m = write_map(folder, grid, (1, 1), [("A", "apples", (1, 2)), ("B", "bread", (1, 3))])
            lst = write_list(folder, [("A", None), ("B", None)])
            done = run_cli("compare", "--map", m, "--list", lst)
            self.assertTrue(1 <= done.returncode <= 125)
            self.assertNotIn("Traceback", done.stderr)
            self.assertIn("B", done.stderr)


if __name__ == "__main__":
    unittest.main()
