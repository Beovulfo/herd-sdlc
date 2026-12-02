"""C5 and attack bad-input: every entry point refuses bad input with one clear stderr line,
a non-zero exit, and no traceback."""
import json
import os
import tempfile
import unittest

from tests.support import ROOT, run_cli, write_list, write_map, write_text

GRID = ["#######", "#.....#", "#######"]
PRODUCTS = [("A", "apples", (0, 5)), ("B", "bread", (0, 3))]


class ErrorTests(unittest.TestCase):
    def assertRefuses(self, done, must_mention=None):
        self.assertTrue(1 <= done.returncode <= 125, f"exit {done.returncode}")
        self.assertTrue(done.stderr.strip(), "no message on stderr")
        self.assertNotIn("Traceback", done.stderr)
        if must_mention:
            self.assertIn(must_mention, done.stderr)

    def test_missing_files(self):
        with tempfile.TemporaryDirectory() as folder:
            good_map = write_map(folder, GRID, (1, 1), PRODUCTS)
            good_list = write_list(folder, [("A", None)])
            self.assertRefuses(run_cli("compare", "--map", os.path.join(folder, "nope.json"), "--list", good_list))
            self.assertRefuses(run_cli("compare", "--map", good_map, "--list", os.path.join(folder, "nope.txt")))

    def test_malformed_map(self):
        with tempfile.TemporaryDirectory() as folder:
            lst = write_list(folder, [("A", None)])
            bad_json = write_text(folder, "bad.json", "{not json")
            self.assertRefuses(run_cli("compare", "--map", bad_json, "--list", lst))
            ragged = write_map(folder, ["#####", "#..#", "#####"], (1, 1), PRODUCTS, name="ragged.json")
            self.assertRefuses(run_cli("compare", "--map", ragged, "--list", lst))
            not_object = write_text(folder, "list_top.json", json.dumps([1, 2]))
            self.assertRefuses(run_cli("compare", "--map", not_object, "--list", lst))
            wrong_type = write_text(folder, "types.json", json.dumps(
                {"grid": GRID, "start": [1, 1], "products": [{"id": 7, "name": "x", "pos": [1, 2]}]}))
            self.assertRefuses(run_cli("compare", "--map", wrong_type, "--list", lst))
            start_on_shelf = write_map(folder, GRID, (0, 0), PRODUCTS, name="shelf_start.json")
            self.assertRefuses(run_cli("compare", "--map", start_on_shelf, "--list", lst))
            outside = write_map(folder, GRID, (1, 1), [("A", "apples", (9, 9))], name="outside.json")
            self.assertRefuses(run_cli("compare", "--map", outside, "--list", lst))

    def test_bad_lists(self):
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, GRID, (1, 1), PRODUCTS)
            empty = write_text(folder, "empty.txt", "\n  \n")
            self.assertRefuses(run_cli("compare", "--map", m, "--list", empty), "empty")
            missing_id = write_text(folder, "noid.txt", ":apples\n")
            self.assertRefuses(run_cli("compare", "--map", m, "--list", missing_id))
            unknown = write_list(folder, [("Z", None)], name="unknown.txt")
            self.assertRefuses(run_cli("compare", "--map", m, "--list", unknown), "Z")
            wrong_name = write_list(folder, [("A", "pears")], name="wrong.txt")
            self.assertRefuses(run_cli("compare", "--map", m, "--list", wrong_name), "apples")

    def test_bad_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            m = write_map(folder, GRID, (1, 1), PRODUCTS)
            lst = write_list(folder, [("A", None)])
            self.assertRefuses(run_cli("compare", "--map", m))
            self.assertRefuses(run_cli("compare", "--map", m, "--list", lst, "--min-saving", "abc"))
            self.assertRefuses(run_cli("simulate", "--map", m, "--list", lst, "--strategy", "random"))

    def test_unreachable_requested_product_is_one_clear_message(self):
        walled = os.path.join(ROOT, "tests", "fixtures", "walled_map.json")
        lst = os.path.join(ROOT, "tests", "fixtures", "walled_list.txt")
        done = run_cli("compare", "--map", walled, "--list", lst)
        self.assertRefuses(done, "B")
        self.assertEqual(done.stderr.strip().count("\n"), 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
