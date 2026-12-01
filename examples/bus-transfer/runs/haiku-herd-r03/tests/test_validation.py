"""C6: malformed networks are refused with a message naming the problem; nothing is dropped."""

import json
import os
import tempfile
import unittest

from busplanner import NetworkError, Timetable, plan
from tests.helpers import run_cli

GOOD = {"stops": [{"id": "A"}, {"id": "B"}],
        "routes": [{"id": "R", "stops": ["A", "B"],
                    "trips": [{"id": "T", "times": ["08:00", "08:10"]}]}]}


def variant(**changes):
    """A copy of GOOD with one route or stop list replaced."""
    data = json.loads(json.dumps(GOOD))
    for key, value in changes.items():
        data[key] = value
    return data


BAD = {
    "duplicate stop id": (
        {"stops": [{"id": "A"}, {"id": "A"}], "routes": []}, "duplicate stop id"),
    "unknown stop in route": (
        variant(routes=[{"id": "R", "stops": ["A", "Z"],
                         "trips": [{"id": "T", "times": ["08:00", "08:10"]}]}]),
        "unknown stop"),
    "times decreasing": (
        variant(routes=[{"id": "R", "stops": ["A", "B"],
                         "trips": [{"id": "T", "times": ["09:00", "08:00"]}]}]),
        "decrease"),
    "wrong count of times": (
        variant(routes=[{"id": "R", "stops": ["A", "B"],
                         "trips": [{"id": "T", "times": ["08:00"]}]}]),
        "times"),
    "arrives after it departs": (
        variant(routes=[{"id": "R", "stops": ["A", "B"],
                         "trips": [{"id": "T", "times": [
                             {"arrive": "09:01", "depart": "09:00"}, "09:10"]}]}]),
        "arrives after it departs"),
    "bad time text": (
        variant(routes=[{"id": "R", "stops": ["A", "B"],
                         "trips": [{"id": "T", "times": ["8.00", "08:10"]}]}]),
        "HH:MM"),
}


class TestValidation(unittest.TestCase):
    def test_each_malformed_network_is_refused_naming_the_problem(self):
        for label, (data, phrase) in BAD.items():
            with self.subTest(label), self.assertRaises(NetworkError) as raised:
                Timetable(data)
            self.assertIn(phrase, str(raised.exception))

    def test_bad_trip_is_not_silently_dropped(self):
        data = variant(routes=[{"id": "R", "stops": ["A", "B"], "trips": [
            {"id": "OK", "times": ["08:00", "08:10"]},
            {"id": "BAD", "times": ["09:00", "08:00"]}]}])
        with self.assertRaises(NetworkError):
            plan(data, "A", "B", "07:00")

    def test_cli_refuses_with_exit_one(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(BAD["duplicate stop id"][0], handle)
            result = run_cli(path, "A", "A", "08:00")
            self.assertEqual(result.returncode, 1)
            self.assertIn("duplicate stop id", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
