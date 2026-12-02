"""C5 and attack bad-input: every entry point, one clear message, non-zero exit, no traceback."""

import os
import tempfile
import unittest

from tests.support import FIXTURES, run_cli

GOOD_MAP = "#######\n#S...A#\n#######\n---\nA1:apple:1,5\n"


def write(tmp, name, data):
    path = os.path.join(tmp, name)
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(path, mode) as f:
        f.write(data)
    return path


class BadInput(unittest.TestCase):
    def assertRefused(self, res):
        self.assertNotEqual(res.returncode, 0)
        self.assertNotEqual(res.returncode, 1, "exit 1 is reserved for a failing check")
        self.assertEqual(res.stdout, "")
        self.assertIn("routeopt", res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertTrue(res.stderr.strip())

    def run_with(self, map_text=None, list_text="A1:apple\n", map_bytes=None, list_bytes=None):
        with tempfile.TemporaryDirectory() as tmp:
            mp = write(tmp, "s.map", map_bytes if map_bytes is not None else (map_text or GOOD_MAP))
            lp = write(tmp, "s.list", list_bytes if list_bytes is not None else list_text)
            return run_cli(mp, lp)

    def test_missing_map_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertRefused(run_cli(os.path.join(tmp, "nope.map"), FIXTURES + "/one.list"))

    def test_missing_list_file(self):
        self.assertRefused(run_cli(FIXTURES + "/tiny.map", "/nonexistent/list.txt"))

    def test_map_is_a_directory(self):
        self.assertRefused(run_cli(FIXTURES, FIXTURES + "/one.list"))

    def test_empty_map(self):
        self.assertRefused(self.run_with(map_text=""))

    def test_map_without_separator(self):
        self.assertRefused(self.run_with(map_text="#S.#\n"))

    def test_ragged_grid_row(self):
        self.assertRefused(self.run_with(map_text="#S..#\n#..\n---\nA1:apple:0,2\n"))

    def test_unknown_grid_character(self):
        self.assertRefused(self.run_with(map_text="#S.X#\n---\nA1:apple:0,2\n"))

    def test_no_start_cell(self):
        self.assertRefused(self.run_with(map_text="#..#\n---\nA1:apple:0,2\n"))

    def test_two_start_cells(self):
        self.assertRefused(self.run_with(map_text="#SS#\n---\nA1:apple:0,2\n"))

    def test_product_coordinates_not_numbers(self):
        self.assertRefused(self.run_with(map_text="#S..#\n---\nA1:apple:x,2\n"))

    def test_product_outside_grid(self):
        self.assertRefused(self.run_with(map_text="#S..#\n---\nA1:apple:9,2\n"))

    def test_map_product_line_malformed(self):
        self.assertRefused(self.run_with(map_text="#S..#\n---\nA1 apple 0,2\n"))

    def test_empty_list(self):
        self.assertRefused(self.run_with(list_text="\n  \n"))

    def test_list_entry_without_id(self):
        self.assertRefused(self.run_with(list_text="apple\n"))

    def test_unknown_product_id(self):
        self.assertRefused(self.run_with(list_text="Z9:zebra\n"))

    def test_list_name_does_not_match_map(self):
        self.assertRefused(self.run_with(list_text="A1:pear\n"))

    def test_list_not_utf8(self):
        self.assertRefused(self.run_with(list_bytes=b"A1:\xff\xfe\n"))

    def test_negative_pick_seconds(self):
        with tempfile.TemporaryDirectory() as tmp:
            mp = write(tmp, "s.map", GOOD_MAP)
            lp = write(tmp, "s.list", "A1:apple\n")
            res = run_cli(mp, lp, "--pick-seconds", "-1")
        self.assertRefused(res)


class OneBadPart(unittest.TestCase):
    def test_requested_unreachable_entry_fails(self):
        res = run_cli(FIXTURES + "/walled.map", FIXTURES + "/walled.list")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("B7", res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertEqual(res.stdout, "")

    def test_unrequested_unreachable_entry_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            lp = write(tmp, "only_apple.list", "A1:apple\n")
            res = run_cli(FIXTURES + "/walled.map", lp, "--summary")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stderr, "")
        self.assertEqual(len(res.stdout.strip().split("\n")), 3)


if __name__ == "__main__":
    unittest.main()
