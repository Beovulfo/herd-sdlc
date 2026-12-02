"""Attack: other-reading. The hand case in every reading a reader could take for it,
generated here without any routeopt code. The program serves each one itself."""
import unittest

from routeopt.sim import simulate

EXPECTED = ["optimized: time=15s distance=6",
            "baseline: time=23s distance=14",
            "saving: 34.8%"]

# Reading 1: product coordinates point at the shelf cell (picked from the aisle beside it).
MAP_SHELF = """GRID
#######
S.....E
#######
PRODUCTS
P1|milk|5|0
P2|bread|1|2
P3|eggs|3|0
"""

# Reading 2: product coordinates point at the aisle cell the picker stands on.
MAP_AISLE = """GRID
#######
S.....E
#######
PRODUCTS
P1|milk|5|1
P2|bread|1|1
P3|eggs|3|1
"""

# Reading 3: the same map with Windows line endings.
MAP_CRLF = MAP_SHELF.replace("\n", "\r\n")

LIST_LINES = "P1:milk\nP2:bread\nP3:eggs\n"
LIST_COMMA = "P1:milk,P2:bread,P3:eggs\n"
LIST_BARE = "P1\nP2\nP3\n"
LIST_CRLF = "P1:milk\r\nP2:bread\r\nP3:eggs\r\n"
LIST_BLANKS = "\nP1:milk\n\nP2:bread\nP3:eggs\n\n"


class ReadingTests(unittest.TestCase):
    def check(self, m, lst):
        _, summ = simulate(m, lst)
        self.assertEqual(summ, EXPECTED)

    def test_shelf_reading_all_list_readings(self):
        for lst in (LIST_LINES, LIST_COMMA, LIST_BARE, LIST_CRLF, LIST_BLANKS):
            self.check(MAP_SHELF, lst)

    def test_aisle_reading(self):
        for lst in (LIST_LINES, LIST_COMMA, LIST_BARE):
            self.check(MAP_AISLE, lst)

    def test_crlf_map(self):
        self.check(MAP_CRLF, LIST_LINES)
        self.check(MAP_CRLF, LIST_COMMA)


if __name__ == "__main__":
    unittest.main()
