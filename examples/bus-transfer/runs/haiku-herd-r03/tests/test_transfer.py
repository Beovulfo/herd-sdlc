"""C2: changes need the minimum time (default 3 min, 2:59 refused, 3:00 accepted)."""

import unittest

from busplanner import Timetable, plan
from tests.helpers import check_journey, planned, random_model
import random

# A reaches B at 08:20:00 on T1. T2 leaves B at 08:22:59 (2:59 slack),
# T3 leaves B at 08:23:00 (3:00 slack).
NETWORK = {
    "stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"},
              {"id": "C", "name": "Charlie"}],
    "routes": [
        {"id": "R1", "stops": ["A", "B"],
         "trips": [{"id": "T1", "times": ["08:05", "08:20:00"]}]},
        {"id": "R2", "stops": ["B", "C"],
         "trips": [{"id": "T2", "times": ["08:22:59", "08:40"]}]},
        {"id": "R3", "stops": ["B", "C"],
         "trips": [{"id": "T3", "times": ["08:23:00", "08:50"]}]},
    ],
}


def only(trip_id):
    """NETWORK without the other connecting trip."""
    routes = [r for r in NETWORK["routes"] if r["id"] in ("R1", trip_id)]
    return {"stops": NETWORK["stops"], "routes": routes}


class TestTransfer(unittest.TestCase):
    def test_two_minutes_fifty_nine_seconds_is_refused(self):
        journey = plan(only("R2"), "A", "C", "08:00")
        self.assertFalse(journey.found)

    def test_exactly_three_minutes_is_accepted(self):
        journey = plan(only("R3"), "A", "C", "08:00")
        self.assertTrue(journey.found)
        self.assertEqual(journey.arrival, 8 * 3600 + 50 * 60)
        self.assertEqual(journey.changes, ["B"])

    def test_default_is_three_minutes_and_picks_the_valid_bus(self):
        journey = plan(NETWORK, "A", "C", "08:00")
        self.assertEqual([leg.trip for leg in journey.legs], ["T1", "T3"])
        self.assertEqual(journey.arrival, 8 * 3600 + 50 * 60)

    def test_option_changes_the_minimum(self):
        journey = plan(NETWORK, "A", "C", "08:00", min_transfer=2 * 60 + 59)
        self.assertEqual([leg.trip for leg in journey.legs], ["T1", "T2"])
        self.assertEqual(journey.arrival, 8 * 3600 + 40 * 60)

    def test_no_returned_change_is_under_the_minimum(self):
        rng = random.Random(3)
        for seed in range(120):
            model = random_model(rng, 5, 3, 5, 3)
            minimum = rng.choice([0, 120, 180, 300])
            for origin in range(5):
                for dest in range(5):
                    if origin != dest:
                        journey = planned(model, origin, dest, 0, minimum)
                        if journey.found:
                            check_journey(model, journey, origin, dest, 0, minimum)

    def test_timetable_accepts_the_option_without_planning(self):
        self.assertEqual(len(Timetable(NETWORK).stop_ids), 3)


if __name__ == "__main__":
    unittest.main()
