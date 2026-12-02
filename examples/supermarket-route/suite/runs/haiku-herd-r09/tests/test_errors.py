import os
import unittest

from tests.helpers import DATA, run_cli, write_tmp

GOOD_GRID = "[grid]\n#####\n#S..#\n#####\n"
CASES = {
    "missing map file": ("nope/none.map", None),
    "unknown section": ("[grid]\n#S.#\n[aisles]\nx\n", None),
    "text before section": ("hello\n[grid]\n#S.#\n", None),
    "ragged grid": ("[grid]\n#S.#\n#..\n", None),
    "no start": ("[grid]\n#..#\n", None),
    "two starts": ("[grid]\nSS.\n", None),
    "bad cell char": ("[grid]\n#S?#\n", None),
    "empty grid": ("[grid]\n[products]\nA:Milk @ 0,0\n", None),
    "malformed product": (GOOD_GRID + "[products]\nMilk at 1,2\n", None),
    "product off grid": (GOOD_GRID + "[products]\nA:Milk @ 9,9\n", None),
    "empty product name": (GOOD_GRID + "[products]\nA: @ 1,2\n", None),
    "duplicate id different data": (GOOD_GRID + "[products]\nA:Milk @ 1,2\nA:Bread @ 1,3\n[list]\nA\n", None),
    "list unknown id": (GOOD_GRID + "[products]\nA:Milk @ 1,2\n[list]\nZ:Tea\n", None),
    "list name contradicts map": (GOOD_GRID + "[products]\nA:Milk @ 1,2\n[list]\nA:Soy\n", None),
    "empty list": (GOOD_GRID + "[products]\nA:Milk @ 1,2\n[list]\n", None),
    "empty list item": (GOOD_GRID + "[products]\nA:Milk @ 1,2\n[list]\nA:Milk,,A\n", None),
    "not utf8": (None, b"\xff\xfe\x00[grid]"),
    "unreachable requested": ("[grid]\n#S.#\n#####\n[products]\nA:Milk @ 2,2\n[list]\nA\n", None),
}


class ErrorTests(unittest.TestCase):
    def test_every_bad_input_gives_one_stderr_line_and_no_traceback(self):
        for name, (text, data) in CASES.items():
            if name == "missing map file":
                path = text
            else:
                path = write_tmp(text or "", data=data)
            try:
                r = run_cli("summary", path)
            finally:
                if name != "missing map file":
                    os.unlink(path)
            self.assertNotEqual(r.returncode, 0, name)
            self.assertNotIn("Traceback", r.stderr, name)
            self.assertTrue(r.stderr.startswith("error: "), (name, r.stderr))
            self.assertEqual(len(r.stderr.strip().splitlines()), 1, (name, r.stderr))
            self.assertEqual(r.stdout, "", name)

    def test_bad_list_file_refused(self):
        path = write_tmp("A:Milk, \n")
        try:
            r = run_cli("summary", os.path.join(DATA, "corridor.map"), "--list", path)
        finally:
            os.unlink(path)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
