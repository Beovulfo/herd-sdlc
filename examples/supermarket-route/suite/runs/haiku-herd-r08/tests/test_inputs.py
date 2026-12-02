"""C2: every requested product is located and served, from grid or graph maps, inline or --list."""

import unittest

from .support import check_trace, grid_scenario, run_cli, write_file

GRID_ROWS = ["S.#..", ".....", "....E"]
PRODUCTS = [("1", "milk", (1, 4)), ("2", "eggs", (0, 3))]

GRAPH = """EDGES
S A 2
A B 3
B E 1
A C 4
C E 2
PRODUCTS
1:milk@A
2:eggs@B
3:bread@C
LIST
2:eggs, 1:milk
"""


def route_ids(stdout):
    return [tok.split(":", 1)[0] for tok in stdout.splitlines()[0].split(": ", 1)[1].split()]


class InputTests(unittest.TestCase):
    def test_grid_map_with_inline_list_serves_every_requested_product(self):
        text = grid_scenario(GRID_ROWS, PRODUCTS, ["2", "1"])
        run = run_cli(write_file(text))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(sorted(route_ids(run.stdout)), ["1", "2"])
        problems, _ = check_trace(text, run.stdout)
        self.assertEqual(problems, [])

    def test_list_in_its_own_file_with_comma_separated_products(self):
        scenario = grid_scenario(GRID_ROWS, PRODUCTS, ["1"])
        list_file = write_file("2:eggs, 1:milk\n", "list.txt")
        run = run_cli(write_file(scenario), "--list", list_file)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(sorted(route_ids(run.stdout)), ["1", "2"])

    def test_one_product_per_line_list_file(self):
        scenario = grid_scenario(GRID_ROWS, PRODUCTS, ["1"])
        list_file = write_file("1:milk\n2:eggs\n", "list.txt")
        run = run_cli(write_file(scenario), "--list", list_file)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(sorted(route_ids(run.stdout)), ["1", "2"])

    def test_graph_map_serves_every_requested_product(self):
        run = run_cli(write_file(GRAPH))
        self.assertEqual(run.returncode, 0, run.stderr)
        # Milk on A lies on the way to B: S-A-B-E = 6, against S-A-B-A-E = 12 for eggs first.
        self.assertEqual(route_ids(run.stdout), ["1", "2"])
        self.assertIn("pick 2:eggs at B", run.stdout)
        self.assertIn("pick 1:milk at A", run.stdout)
        self.assertIn("KPI strategy=optimized", run.stdout.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
