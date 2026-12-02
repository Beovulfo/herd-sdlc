"""Attack other-reading: each input reading a person could take is served by the program itself.
Inputs below are written by plain code that calls no project code."""
import tempfile
import unittest

from tests.support import parse_compare, run_cli, write_text

# Readings of the human's words: the MAP (products on shelf cells, or on walkable cells) and the
# LIST (one per line, comma separated, id only, case or spaces differing from the map).
CORRIDOR = ["#######", "#.....#", "#######"]
EXPECTED = (8, 23, 10, 25, 8.0)  # optimized distance, time, list-order distance, time, saving %


def expect(result):
    got = (result["opt_distance"], result["opt_time"], result["list_distance"],
           result["list_time"], result["saving"])
    return got == EXPECTED, got


class ReadingTests(unittest.TestCase):
    def map_json(self, products):
        import json
        return json.dumps({"grid": CORRIDOR, "start": [1, 1], "products": products})

    def run_case(self, folder, map_text, list_text):
        m = write_text(folder, "map.json", map_text)
        lst = write_text(folder, "list.txt", list_text)
        return run_cli("compare", "--map", m, "--list", lst)

    def test_products_on_shelf_cells(self):
        shelves = [{"id": "A", "name": "apples", "pos": [0, 5]},
                   {"id": "B", "name": "bread", "pos": [0, 3]},
                   {"id": "C", "name": "cheese", "pos": [2, 2]}]
        with tempfile.TemporaryDirectory() as folder:
            done = self.run_case(folder, self.map_json(shelves), "A:apples\nC:cheese\nB:bread\n")
            self.assertEqual(done.returncode, 0, done.stderr)
            ok, got = expect(parse_compare(done.stdout))
            self.assertTrue(ok, got)

    def test_products_on_walkable_cells(self):
        walkable = [{"id": "A", "name": "apples", "pos": [1, 5]},
                    {"id": "B", "name": "bread", "pos": [1, 3]},
                    {"id": "C", "name": "cheese", "pos": [1, 2]}]
        with tempfile.TemporaryDirectory() as folder:
            done = self.run_case(folder, self.map_json(walkable), "A:apples\nC:cheese\nB:bread\n")
            self.assertEqual(done.returncode, 0, done.stderr)
            ok, got = expect(parse_compare(done.stdout))
            self.assertTrue(ok, got)

    def test_list_readings(self):
        shelves = [{"id": "A", "name": "apples", "pos": [0, 5]},
                   {"id": "B", "name": "bread", "pos": [0, 3]},
                   {"id": "C", "name": "cheese", "pos": [2, 2]}]
        map_text = self.map_json(shelves)
        variants = {
            "one per line": "A:apples\nC:cheese\nB:bread",
            "comma separated": "A:apples,C:cheese,B:bread",
            "id only": "A\nC\nB",
            "case and spaces differ": "A: Apples \nC:CHEESE\nB:  bread",
        }
        with tempfile.TemporaryDirectory() as folder:
            for label, list_text in variants.items():
                done = self.run_case(folder, map_text, list_text)
                self.assertEqual(done.returncode, 0, f"{label}: {done.stderr}")
                ok, got = expect(parse_compare(done.stdout))
                self.assertTrue(ok, f"{label}: {got}")


if __name__ == "__main__":
    unittest.main()
