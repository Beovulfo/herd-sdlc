import os
import unittest

from tests.helpers import DATA, run_cli, write_tmp

EXPECTED = ("list-order: distance=14.0 m time=29.0 s\n"
            "optimized: distance=10.0 m time=25.0 s\n"
            "saving: 13.8%\n")

# the same corridor in other readings of the same input
READINGS = {
    "products before grid, CRLF, spaces": (
        "[products]\r\n 1 : Milk @ 1 , 6\r\n2:Bread @ 1,2\r\n3:Eggs@1,4\r\n\r\n[grid]\r\n#########\r\n#S......#\r\n#########\r\n[list]\r\n1:Milk\r\n2:Bread\r\n3:Eggs\r\n"),
    "list comma separated on one line": (
        "[grid]\n#########\n#S......#\n#########\n[products]\n1:Milk @ 1,6\n2:Bread @ 1,2\n3:Eggs @ 1,4\n[list]\n1:Milk, 2:Bread, 3:Eggs\n"),
    "list as ids only": (
        "[grid]\n#########\n#S......#\n#########\n[products]\n1:Milk @ 1,6\n2:Bread @ 1,2\n3:Eggs @ 1,4\n[list]\n1\n2\n3\n"),
}


class ReadingTests(unittest.TestCase):
    def test_corridor_case_matches_expected_output(self):
        r = run_cli("summary", os.path.join(DATA, "corridor.map"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, EXPECTED)

    def test_other_readings_give_the_same_answer(self):
        for name, text in READINGS.items():
            path = write_tmp(text)
            try:
                r = run_cli("summary", path)
            finally:
                os.unlink(path)
            self.assertEqual(r.returncode, 0, (name, r.stderr))
            self.assertEqual(r.stdout, EXPECTED, name)

    def test_shelf_placement_versus_floor_placement(self):
        # same product on a shelf cell (picked from the floor face above it) and on the floor
        shelf = "[grid]\n#####\n#S..#\n#####\n[products]\nA:Milk @ 0,2\n[list]\nA\n"
        floor = "[grid]\n#####\n#S..#\n#####\n[products]\nA:Milk @ 1,2\n[list]\nA\n"
        outs = []
        for text in (shelf, floor):
            path = write_tmp(text)
            try:
                r = run_cli("simulate", path)
            finally:
                os.unlink(path)
            self.assertEqual(r.returncode, 0, r.stderr)
            outs.append(r.stdout)
        self.assertIn("pick A", outs[0])
        self.assertIn("pick A", outs[1])


if __name__ == "__main__":
    unittest.main()
