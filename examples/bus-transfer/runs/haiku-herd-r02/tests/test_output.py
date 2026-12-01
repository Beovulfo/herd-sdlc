"""C7: the text output has one line per Depart, Take, Change and Arrive; --json gives the same legs."""
import json
import re
import unittest

from tests.test_support import cli_on

RAW = {"stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"}, {"id": "C", "name": "Charlie"}],
       "routes": [
           {"id": "R1", "stops": ["A", "B"], "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]},
           {"id": "R2", "stops": ["B", "C"], "trips": [{"id": "u2", "times": ["08:13", "08:35:30"]}]},
       ]}

LINE = {
    "depart": re.compile(r"^Depart (\S+) at (\d+:\d\d(?::\d\d)?)$"),
    "take": re.compile(r"^Take (\S+) from (\S+) at (\d+:\d\d(?::\d\d)?) to (\S+) at (\d+:\d\d(?::\d\d)?)$"),
    "change": re.compile(r"^Change at (\S+) \(wait (\d+ min(?: \d+ s)?)\)$"),
    "arrive": re.compile(r"^Arrive (\S+) at (\d+:\d\d(?::\d\d)?)$"),
}


class Output(unittest.TestCase):
    def test_text_has_one_line_per_part_in_order(self):
        proc = cli_on(RAW, ["A", "C", "08:00"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = proc.stdout.splitlines()
        self.assertEqual(lines[0], "Depart A at 08:00")
        self.assertEqual(lines[1], "Take R1 from A at 08:00 to B at 08:10")
        self.assertEqual(lines[2], "Change at B (wait 3 min)")
        self.assertEqual(lines[3], "Take R2 from B at 08:13 to C at 08:35:30")
        self.assertEqual(lines[4], "Arrive C at 08:35:30")
        self.assertEqual(len(lines), 5)
        for line in lines:
            self.assertTrue(any(p.match(line) for p in LINE.values()), line)

    def test_json_legs_match_text_legs(self):
        text = cli_on(RAW, ["A", "C", "08:00"]).stdout.splitlines()
        got = json.loads(cli_on(RAW, ["A", "C", "08:00"], json_out=True).stdout)
        takes = [LINE["take"].match(line).groups() for line in text if line.startswith("Take ")]
        self.assertEqual(len(takes), len(got["legs"]))
        for (route, frm, board, to, alight), leg in zip(takes, got["legs"]):
            self.assertEqual([leg["route"], leg["from"], leg["board"], leg["to"], leg["alight"]],
                             [route, frm, board, to, alight])
        self.assertEqual(got["departure"], "08:00")
        self.assertEqual(got["arrival"], "08:35:30")
        self.assertEqual(got["legs"][0]["trip"], "t1")


if __name__ == "__main__":
    unittest.main()
