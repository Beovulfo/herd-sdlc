"""Every reading of the human's words gives the same journey, with no preparation."""

import random
import unittest

from busplanner import plan
from tests.helpers import ROOT, network_of, random_model, run_cli, write_json
import tempfile, os

TWO_BUS = {
    "stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"},
              {"id": "C", "name": "Charlie"}],
    "routes": [
        {"id": "R1", "stops": ["A", "B"], "trips": [{"id": "T1", "times": ["08:05", "08:20"]}]},
        {"id": "R2", "stops": ["B", "C"], "trips": [{"id": "T2", "times": ["08:22", "08:40"]},
                                                    {"id": "T3", "times": ["08:25", "08:50"]}]},
        {"id": "R3", "stops": ["A", "C"], "trips": [{"id": "T4", "times": ["08:00", "09:30"]}]},
    ],
}


def legs_of(journey):
    return [(l.route, l.trip, l.board, l.board_time, l.alight, l.alight_time)
            for l in journey.legs]


class TestReadings(unittest.TestCase):
    def test_time_forms_and_stop_names_give_the_same_journey(self):
        expected = legs_of(plan(TWO_BUS, "A", "C", "08:00"))
        self.assertEqual([leg[1] for leg in expected], ["T1", "T3"])
        for origin, dest, depart in [("Alpha", "Charlie", "8:00"),
                                     ("A", "Charlie", "08:00:00"),
                                     ("Alpha", "C", "8:00:00")]:
            with self.subTest(origin=origin, dest=dest, depart=depart):
                self.assertEqual(legs_of(plan(TWO_BUS, origin, dest, depart)), expected)

    def test_hh_mm_ss_and_arrive_depart_readings_agree(self):
        rng = random.Random(8)
        for seed in range(30):
            model = random_model(rng, 4, 3, 4, 3)
            plain = network_of(model)
            seconds_form = network_of(model, seconds=True)
            origin, dest = rng.sample(range(4), 2)
            a = plan(plain, f"S{origin}", f"S{dest}", 3600 * 8)
            b = plan(seconds_form, f"S{origin}", f"S{dest}", "08:00:00")
            self.assertEqual(legs_of(a), legs_of(b), f"seed {seed}")

    def test_cli_accepts_names_and_times(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            write_json(path, TWO_BUS)
            result = run_cli(path, "Alpha", "Charlie", "8:00")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("arrive C 08:50", result.stdout)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
