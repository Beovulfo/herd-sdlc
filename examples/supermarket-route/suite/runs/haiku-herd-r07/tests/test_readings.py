"""Attack: other reading. The supported readings of the inputs give the same answer:
CRLF line endings, blank lines, the list in --list or in a LIST block, row,col coordinates.
Other readings (inline ids in cells, x,y order, comma-separated lists) are refused, not guessed."""
import os
import tempfile
import unittest

from . import support as s

HAND_TEXT = open(s.fixture("hand", "map.txt"), encoding="utf-8").read()
EXPECTED = [
    "KPI route=optimized time_to_prepare=23 distance=8",
    "KPI route=baseline time_to_prepare=25 distance=10",
    "SAVING time=8.0%",
    "SAVING distance=20.0%",
]


def _write(text, newline=None):
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline=newline)
    handle.write(text)
    handle.close()
    return handle.name


class ReadingTests(unittest.TestCase):

    def test_hand_case_matches_expected_output(self):
        code, out, err = s.run_cli("--map", s.fixture("hand", "map.txt"), "--summary")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines(), EXPECTED)

    def test_crlf_line_endings(self):
        path = _write(HAND_TEXT.replace("\n", "\r\n"), newline="")
        try:
            code, out, err = s.run_cli("--map", path, "--summary")
        finally:
            os.unlink(path)
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines(), EXPECTED)

    def test_blank_lines_in_list_ignored(self):
        path = _write("\n1:Milk\n\n2:Eggs\n\n3:Salt\n\n")
        try:
            code, out, err = s.run_cli("--map", s.fixture("hand", "map.txt"), "--list", path, "--summary")
        finally:
            os.unlink(path)
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines()[0], "KPI route=optimized time_to_prepare=23 distance=8")

    def test_list_in_map_block_same_as_list_file(self):
        code_a, out_a, _ = s.run_cli("--map", s.fixture("hand", "map.txt"), "--summary")
        code_b, out_b, _ = s.run_cli("--map", s.fixture("hand", "map.txt"), "--list", s.fixture("hand", "list.txt"), "--summary")
        self.assertEqual((code_a, out_a), (code_b, out_b))
        self.assertEqual(code_a, 0)

    def test_row_col_coordinates(self):
        # "@ r,c" is row first: 1:Milk @ 2,2 is row 2, column 2, a # cell in the hand map.
        text = HAND_TEXT.replace("1:Milk @ 2,2", "1:Milk @ 2,2")
        self.assertEqual(s.parse_products(text)["1"], ("Milk", 2, 2))
        self.assertEqual(s.parse_rows(text)[2][2], "#")
        code, out, err = s.run_cli("--map", s.fixture("hand", "map.txt"), "--summary")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines(), EXPECTED)

    def test_unsupported_comma_separated_list_is_refused(self):
        path = _write("1:Milk, 2:Eggs, 3:Salt\n")
        try:
            code, out, err = s.run_cli("--map", s.fixture("hand", "map.txt"), "--list", path)
        finally:
            os.unlink(path)
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
