"""Attack other-reading: each input is served in every reading a person could give it.

Readings of the map: products on shelf cells (standard), products on floor cells,
CRLF line endings, trailing blanks, no final newline.
Readings of the list: one per line, all on one line with commas, blanks, spaces, CRLF.
Expected answers are worked by hand for the hand case: list order 14 steps, optimized 10 steps,
both with 3 picks at 5 s and 1 s per step: 29.0 s, 25.0 s, saving 13.8%.
"""

import os
import tempfile
import unittest

from tests.support import run_cli

SHELF_MAP = "#########\n#S......#\n#########\n---\nA1:apple:0,2\nB7:bread:0,6\nC3:cheese:2,4\n"
FLOOR_MAP = "#########\n#S......#\n#########\n---\nA1:apple:1,2\nB7:bread:1,6\nC3:cheese:1,4\n"
EXPECTED = ["list-order: distance=14 time=29.0", "optimized: distance=10 time=25.0", "saving: 13.8%"]


class Readings(unittest.TestCase):
    def serve(self, map_bytes, list_bytes):
        with tempfile.TemporaryDirectory() as tmp:
            mp = os.path.join(tmp, "m.map")
            lp = os.path.join(tmp, "l.list")
            with open(mp, "wb") as f:
                f.write(map_bytes)
            with open(lp, "wb") as f:
                f.write(list_bytes)
            return run_cli(mp, lp, "--summary")

    def assertServed(self, map_bytes, list_bytes):
        res = self.serve(map_bytes, list_bytes)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip().split("\n"), EXPECTED)

    def test_map_products_on_shelf_cells(self):
        self.assertServed(SHELF_MAP.encode(), b"B7:bread\nA1:apple\nC3:cheese\n")

    def test_map_products_on_floor_cells(self):
        self.assertServed(FLOOR_MAP.encode(), b"B7:bread\nA1:apple\nC3:cheese\n")

    def test_map_crlf_trailing_blanks_no_final_newline(self):
        m = "#########  \r\n#S......#\r\n#########\r\n---\r\nA1:apple:0,2\r\nB7:bread:0,6\r\nC3:cheese:2,4"
        self.assertServed(m.encode(), b"B7:bread\nA1:apple\nC3:cheese\n")

    def test_list_comma_separated_on_one_line(self):
        self.assertServed(SHELF_MAP.encode(), b"B7:bread,A1:apple,C3:cheese")

    def test_list_blank_lines_spaces_and_crlf(self):
        self.assertServed(SHELF_MAP.encode(), b"\r\n  B7:bread \r\n\r\nA1:apple\r\n   C3:cheese  \r\n\r\n")


if __name__ == "__main__":
    unittest.main()
