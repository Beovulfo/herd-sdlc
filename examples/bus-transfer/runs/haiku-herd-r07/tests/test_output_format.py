"""C6: the printed journey has one line per step, in the stated form."""

import re
import unittest

from tests import support as S

LINE_PATTERNS = [
    re.compile(r"^depart \d{2}:\d{2} from \S+$"),
    re.compile(r"^board \S+ at \S+ \d{2}:\d{2}$"),
    re.compile(r"^alight \S+ at \S+ \d{2}:\d{2}$"),
    re.compile(r"^arrive \S+ \d{2}:\d{2}$"),
]

DOC = {
    "min_transfer_min": 3,
    "stops": ["A", "B", "C"],
    "routes": [
        {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
        {"id": "R2", "stops": ["B", "C"], "trips": [["08:15", "08:25"]]},
    ],
    "query": {"from": "A", "to": "C", "depart": "08:00"},
}


class TestOutputFormat(unittest.TestCase):
    def test_each_line_has_the_stated_form(self):
        code, out, err = S.run_doc(DOC)
        self.assertEqual(code, 0, err)
        lines = out.split("\n")
        self.assertEqual(lines[-1], "")
        lines = lines[:-1]
        self.assertEqual(len(lines), 6)
        self.assertRegex(lines[0], LINE_PATTERNS[0])
        for line in lines[1:-1]:
            self.assertTrue(any(p.match(line) for p in LINE_PATTERNS[1:3]), line)
        self.assertRegex(lines[-1], LINE_PATTERNS[3])
        self.assertEqual(err, "")

    def test_hours_past_24_are_not_wrapped(self):
        doc = {
            "stops": ["A", "B"],
            "routes": [{"id": "N", "stops": ["A", "B"], "trips": [["25:05", "25:20"]]}],
            "query": {"from": "A", "to": "B", "depart": "25:00"},
        }
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "depart 25:00 from A\nboard N at A 25:05\nalight N at B 25:20\narrive B 25:20\n")

    def test_same_stop_journey_prints_depart_and_arrive_only(self):
        doc = {
            "stops": ["A"],
            "routes": [],
            "query": {"from": "A", "to": "A", "depart": "08:00"},
        }
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "depart 08:00 from A\narrive A 08:00\n")


if __name__ == "__main__":
    unittest.main()
