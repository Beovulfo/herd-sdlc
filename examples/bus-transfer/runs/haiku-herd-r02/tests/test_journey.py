"""C3: hand-solved networks give the earliest arrival, route ids, boarding and alighting, change stops."""
import json
import unittest

from tests.test_support import cli_on

STOPS = [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"},
         {"id": "C", "name": "Charlie"}, {"id": "X", "name": "Xray"}]

# A-B-C by R1 then R2 (change at B, arrives 08:30), and A-C direct on R3 arriving 09:00.
TRANSFER = {"stops": STOPS, "routes": [
    {"id": "R1", "stops": ["A", "B"], "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]},
    {"id": "R2", "stops": ["B", "C"], "trips": [{"id": "u1", "times": ["08:15", "08:30"]}]},
    {"id": "R3", "stops": ["A", "C"], "trips": [{"id": "s1", "times": ["08:05", "09:00"]}]},
]}

# Direct R3 arrives 08:20, earlier than the R1+R2 transfer (08:30).
DIRECT_EARLIER = {"stops": STOPS, "routes": [
    TRANSFER["routes"][0], TRANSFER["routes"][1],
    {"id": "R3", "stops": ["A", "C"], "trips": [{"id": "s1", "times": ["08:05", "08:20"]}]},
]}

# One trip skips X (null); board at B, alight at C.
SKIPS = {"stops": STOPS, "routes": [
    {"id": "R4", "stops": ["A", "X", "B", "C"],
     "trips": [{"id": "k1", "times": ["08:00", None, "08:20", "08:40"]}]},
]}


class HandSolved(unittest.TestCase):
    def test_transfer_earliest_arrival_with_legs_and_change(self):
        proc = cli_on(TRANSFER, ["A", "C", "08:00"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), [
            "Depart A at 08:00",
            "Take R1 from A at 08:00 to B at 08:10",
            "Change at B (wait 5 min)",
            "Take R2 from B at 08:15 to C at 08:30",
            "Arrive C at 08:30",
        ])

    def test_transfer_json_gives_same_legs(self):
        proc = cli_on(TRANSFER, ["A", "C", "08:00"], json_out=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout)
        self.assertEqual(got, {"found": True, "departure": "08:00", "arrival": "08:30", "legs": [
            {"route": "R1", "trip": "t1", "from": "A", "board": "08:00", "to": "B", "alight": "08:10"},
            {"route": "R2", "trip": "u1", "from": "B", "board": "08:15", "to": "C", "alight": "08:30"},
        ]})

    def test_direct_bus_wins_when_earlier(self):
        proc = cli_on(DIRECT_EARLIER, ["A", "C", "08:00"], json_out=True)
        got = json.loads(proc.stdout)
        self.assertEqual(got["arrival"], "08:20")
        self.assertEqual([leg["route"] for leg in got["legs"]], ["R3"])

    def test_board_and_alight_on_a_trip_that_skips_stops(self):
        proc = cli_on(SKIPS, ["B", "C", "08:10"], json_out=True)
        got = json.loads(proc.stdout)
        self.assertEqual(got["legs"], [{"route": "R4", "trip": "k1", "from": "B",
                                        "board": "08:20", "to": "C", "alight": "08:40"}])
        self.assertEqual(got["arrival"], "08:40")

    def test_no_change_needed_on_same_trip(self):
        proc = cli_on(SKIPS, ["A", "C", "08:00"], json_out=True)
        got = json.loads(proc.stdout)
        self.assertEqual(len(got["legs"]), 1)
        self.assertEqual(got["arrival"], "08:40")


if __name__ == "__main__":
    unittest.main()
