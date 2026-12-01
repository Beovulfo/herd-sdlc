"""Other readings of the same words: line endings, spacing, comments, time styles,
times past midnight, departure styles and start equal to destination all get the same answer."""

import os
import tempfile
import unittest

from tests.helpers import Net, brute_earliest, cli, fmt, hm

PLAIN_TRIPS = [("R1", [485, 495, 505]),        # 08:05 08:15 08:25
               ("R2", [1510, 1530]),           # 25:10 25:30 (past midnight)
               ("R3", [487, 540])]             # 08:07 09:00 direct to D
NET = Net(["A", "B", "C", "D"],
          {"R1": ["A", "B", "C"], "R2": ["B", "D"], "R3": ["A", "D"]}, PLAIN_TRIPS)


def plain_text():
    lines = ["stop A", "stop B", "stop C", "stop D",
             "route R1 A B C", "route R2 B D", "route R3 A D",
             "trip R1 08:05 08:15 08:25", "trip R2 25:10 25:30", "trip R3 08:07 09:00"]
    return "\n".join(lines) + "\n"


def messy_text():
    # Windows line endings, extra spaces, comments, times as 8:05 and 08:05:00
    lines = ["# the network, written by hand", "",
             "stop   A  Central", "stop B", "  stop C   # a comment", "stop D",
             "route R1 A B C", "route\tR2   B  D", "route R3 A D",
             "trip R1 8:05 08:15:00 08:25", "  trip   R2  25:10:00 25:30  ",
             "trip R3 08:07:00 09:00 # direct"]
    return "\r\n".join(lines) + "\r\n"


class TestReadings(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self._tmp.cleanup()

    def _file(self, name, text):
        path = os.path.join(self._tmp.name, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    def _answer(self, path, origin, dest, depart):
        code, out, err = cli(path, "--from", origin, "--to", dest, "--depart", depart)
        self.assertEqual(code, 0, err)
        return out

    def test_plain_and_messy_files_give_the_same_answers(self):
        plain = self._file("plain.txt", plain_text())
        messy = self._file("messy.txt", messy_text())
        for origin, dest in [("A", "D"), ("A", "C"), ("B", "D")]:
            for depart in ["08:00", "8:05", "08:05:00"]:
                self.assertEqual(self._answer(plain, origin, dest, depart),
                                 self._answer(messy, origin, dest, depart),
                                 (origin, dest, depart))

    def test_answers_match_brute_force(self):
        plain = self._file("plain.txt", plain_text())
        expected = brute_earliest(NET, "A", "D", hm("08:05"), 3)
        out = self._answer(plain, "A", "D", "8:05")
        self.assertEqual(out.splitlines()[0], f"arrive {fmt(expected)}")

    def test_departure_after_midnight_in_both_styles(self):
        plain = self._file("plain.txt", plain_text())
        expected = brute_earliest(NET, "B", "D", hm("25:00"), 3)
        self.assertEqual(self._answer(plain, "B", "D", "25:00"),
                         f"arrive {fmt(expected)}\nride R2 B 25:10 -> D 25:30\n")
        self.assertEqual(self._answer(plain, "B", "D", "25:00"),
                         self._answer(plain, "B", "D", "25:00:00"))

    def test_start_equal_to_destination(self):
        plain = self._file("plain.txt", plain_text())
        self.assertEqual(self._answer(plain, "C", "C", "08:30"), "arrive 08:30\n")
        self.assertEqual(self._answer(plain, "C", "C", "8:30:00"), "arrive 08:30\n")


if __name__ == "__main__":
    unittest.main()
