"""Other readings: products on shelf cells or aisle cells, and lists as lines, commas or bare
ids, are all served. Test data is built here without calling project code."""

import os
import tempfile
import unittest

from tests.helpers import DATA, cli, write

ROWS = ["....."]
EXPECTED = ["optimized: distance=4 time=14", "list-order: distance=6 time=16", "saving=12.5%"]


def shelf_map():
    # milk and eggs sit on shelf cells (blocked) in a row above the aisle; picked from aisle below
    return {"grid": ["#####", ".....", "#####"], "start": [0, 1],
            "products": [{"id": "1", "name": "milk", "x": 4, "y": 0},
                         {"id": "2", "name": "eggs", "x": 2, "y": 0}]}


class ReadingsTest(unittest.TestCase):
    def test_corridor_case_matches_expected_output(self):
        result = cli("simulate", "--map", f"{DATA}/corridor.json", "--items", "1:milk,2:eggs", "--summary")
        self.assertEqual(result.stdout.splitlines(), EXPECTED)

    def test_list_formats_give_same_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            map_path = write(tmp, "shelf.json", shelf_map())
            formats = {
                "inline commas": ["--items", "1:milk,2:eggs"],
                "lines": ["--list", write(tmp, "l1.txt", "1:milk\n2:eggs\n")],
                "bare ids lines": ["--list", write(tmp, "l2.txt", "1\n2\n")],
                "bare ids commas": ["--items", "1,2"],
            }
            outputs = {}
            for label, args in formats.items():
                with self.subTest(label):
                    result = cli("simulate", "--map", map_path, *args, "--summary")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    outputs[label] = result.stdout
            self.assertEqual(len(set(outputs.values())), 1, outputs)

    def test_shelf_product_picked_from_adjacent_aisle(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = cli("optimize", "--map", write(tmp, "shelf.json", shelf_map()), "--items", "1:milk")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("cell=4,1", result.stdout)


if __name__ == "__main__":
    unittest.main()
