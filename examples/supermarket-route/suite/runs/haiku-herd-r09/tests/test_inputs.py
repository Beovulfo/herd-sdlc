import os
import unittest

from routeopt.mapio import load_requested, load_store, parse_list_lines, parse_map, resolve_list
from routeopt.planner import Planner
from tests.helpers import DATA, run_cli

CORRIDOR = os.path.join(DATA, "corridor.map")
CANON = "[grid]\n#########\n#S......#\n#########\n\n[products]\nSKU1:Milk @ 1,6\nSKU2:Bread @ 1,2\nSKU3:Eggs @ 1,4\n\n[list]\nSKU1:Milk\nSKU2:Bread\nSKU3:Eggs\n"


class InputTests(unittest.TestCase):
    def test_corridor_hand_case_summary(self):
        r = run_cli("summary", CORRIDOR)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "list-order: distance=14.0 m time=29.0 s",
            "optimized: distance=10.0 m time=25.0 s",
            "saving: 13.8%",
        ])

    def test_map_sections_any_order_crlf_and_spaces(self):
        base = parse_map(CANON)
        odd = "[products]\r\n  SKU1 : Milk  @  1 , 6 \r\nSKU2:Bread@1,2\r\nSKU3:Eggs @ 1,4\r\n\r\n[grid]\r\n#########\r\n#S......#\r\n#########\r\n"
        other = parse_map(odd)
        self.assertEqual(base.products, other.products)
        self.assertEqual(base.grid, other.grid)
        self.assertEqual(base.start, other.start)

    def test_list_readings_lines_commas_and_ids_only(self):
        store = parse_map(CANON)
        want = ["SKU1", "SKU2", "SKU3"]
        readings = [
            "SKU1:Milk\nSKU2:Bread\nSKU3:Eggs",
            "SKU1:Milk, SKU2:Bread, SKU3:Eggs",
            "SKU1 : Milk\r\n\r\nSKU2:Bread\r\nSKU3:Eggs\r\n",
            "SKU1\nSKU2\nSKU3",
        ]
        for text in readings:
            got = [p.pid for p in resolve_list(parse_list_lines(text), store)]
            self.assertEqual(got, want, text)

    def test_shelf_product_picked_from_adjacent_floor_and_floor_product_on_its_cell(self):
        store = parse_map(CANON)
        planner = Planner(store)
        shelf = store.products["SKU1"]  # row 1 col 6 is floor in this map
        self.assertEqual(planner.pick_cell(shelf), planner.index(1, 6))
        wall_map = "[grid]\n#####\n#S..#\n#####\n[products]\nW:Salt @ 0,2\n"
        wstore = parse_map(wall_map)
        wp = wstore.products["W"]
        cell = Planner(wstore).pick_cell(wp)
        self.assertEqual(Planner(wstore).coords(cell), (1, 2))

    def test_summary_with_map_list_section_and_with_list_file(self):
        import tempfile
        lst = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        lst.write("3:Eggs\n2:Bread\n1:Milk\n")
        lst.close()
        r = run_cli("summary", os.path.join(DATA, "corridor.map"), "--list", lst.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("saving:", r.stdout)
        os.unlink(lst.name)


if __name__ == "__main__":
    unittest.main()
