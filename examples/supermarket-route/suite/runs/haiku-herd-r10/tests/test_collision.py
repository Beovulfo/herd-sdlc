"""Collisions: distinct products that share a name or a cell both count; the same id with
different data is refused."""

import unittest

from routeopt.simulate import compare
from routeopt.store import parse_items, parse_map
from tests.helpers import DATA, cli


class CollisionTest(unittest.TestCase):
    def test_same_id_different_data_is_refused(self):
        result = cli("optimize", "--map", f"{DATA}/dup_conflict.json", "--items", "1:milk")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("defined twice", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_two_products_on_one_cell_are_both_picked(self):
        data = {"grid": ["....."], "start": [0, 0],
                "products": [{"id": "1", "name": "milk", "x": 3, "y": 0},
                             {"id": "2", "name": "eggs", "x": 3, "y": 0}]}
        store = parse_map(data)
        ids = parse_items("1:milk,2:eggs", store)
        result = compare(store, ids)
        self.assertEqual(sorted(s.item for s in result.optimized.steps if s.action == "pick"), ["1", "2"])
        self.assertEqual(result.optimized.distance, 3)

    def test_two_products_with_the_same_name_both_count(self):
        data = {"grid": ["....."], "start": [0, 0],
                "products": [{"id": "1", "name": "milk", "x": 1, "y": 0},
                             {"id": "2", "name": "milk", "x": 4, "y": 0}]}
        store = parse_map(data)
        ids = parse_items("1:milk\n2:milk", store)
        self.assertEqual(ids, ["1", "2"])
        listorder = compare(store, ids).listorder
        # list order: 1 move, pick id 1, 3 moves, pick id 2 = 6 step records
        self.assertEqual(len(listorder.steps), 6)
        self.assertEqual(sum(s.action == "pick" for s in listorder.steps), 2)


if __name__ == "__main__":
    unittest.main()
