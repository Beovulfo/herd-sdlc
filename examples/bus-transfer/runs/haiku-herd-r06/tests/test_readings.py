"""Every reading of the request gives the same answer without the caller preparing anything:
stops by name or id, times as H:MM, HH:MM or HH:MM:SS, one time per stop or an arrival and a departure per stop."""

import copy
import json
import unittest

from tests.support import HAND_FEED, HAND_TEXT, run_cli_feed


def _hand():
    return copy.deepcopy(HAND_FEED)


def _as_pairs(feed):
    """The same timetable with every single time written as an arrival and departure pair."""
    out = copy.deepcopy(feed)
    for route in out["routes"]:
        route["trips"] = [[e if isinstance(e, list) else [e, e] for e in trip]
                          for trip in route["trips"]]
    return out


class Readings(unittest.TestCase):
    def setUp(self):
        self.expected = HAND_TEXT

    def test_hand_case_by_id_matches_the_hand_solution_exactly(self):
        code, out, err = run_cli_feed(_hand(), ["--from", "A", "--to", "D", "--depart", "08:00"])
        self.assertEqual((code, out), (0, self.expected), err)

    def test_stops_given_by_name(self):
        code, out, err = run_cli_feed(_hand(), ["--from", "Alpha", "--to", "Delta",
                                                "--depart", "08:00"])
        self.assertEqual((code, out), (0, self.expected), err)

    def test_departure_written_without_leading_zero(self):
        code, out, err = run_cli_feed(_hand(), ["--from", "A", "--to", "D", "--depart", "8:00"])
        self.assertEqual((code, out), (0, self.expected), err)

    def test_departure_written_with_seconds(self):
        code, out, err = run_cli_feed(_hand(), ["--from", "A", "--to", "D",
                                                "--depart", "08:00:00"])
        self.assertEqual((code, out), (0, self.expected), err)

    def test_trips_written_as_arrival_and_departure_pairs(self):
        code, out, err = run_cli_feed(_as_pairs(_hand()), ["--from", "A", "--to", "D",
                                                           "--depart", "08:00"])
        self.assertEqual((code, out), (0, self.expected), err)

    def test_change_time_default_and_written_out_agree(self):
        code1, out1, _ = run_cli_feed(_hand(), ["--from", "A", "--to", "D", "--depart", "08:00"])
        code2, out2, _ = run_cli_feed(_hand(), ["--from", "A", "--to", "D", "--depart", "08:00",
                                                "--min-change", "3"])
        self.assertEqual((code1, out1), (code2, out2))

    def test_json_output_for_hand_case(self):
        code, out, err = run_cli_feed(_hand(), ["--from", "A", "--to", "D", "--depart", "08:00",
                                                "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["arrival"], "08:40:00")
        self.assertEqual(data["changes"], ["B"])
        self.assertEqual([leg["trip"] for leg in data["legs"]], [0, 1])


if __name__ == "__main__":
    unittest.main()
