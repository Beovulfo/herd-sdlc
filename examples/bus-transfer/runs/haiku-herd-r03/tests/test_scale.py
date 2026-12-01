"""C3: any network shape and size; the 2000-stop, 60000-trip network is answered."""

import random
import unittest

from tests.helpers import big_model, check_journey, network_of, oracle, planned, random_model
from busplanner import Timetable, plan

SHAPES = [
    # (stops, routes, max path, max trips, overnight)
    (30, 6, 12, 4, False),   # sparse, long routes
    (6, 12, 4, 6, False),    # dense hub, many parallel routes
    (3, 10, 3, 3, True),     # loops and repeated stops, overnight
    (40, 2, 40, 2, False),   # one long chain of stops
    (1, 3, 2, 2, False),     # single stop
]


class TestVariedShapes(unittest.TestCase):
    def test_shapes_match_oracle(self):
        rng = random.Random(11)
        answered = 0
        for stops, routes, path, trips, overnight in SHAPES:
            for _ in range(40):
                model = random_model(rng, stops, routes, path, trips, overnight)
                if stops == 1:
                    continue
                for _ in range(5):
                    origin, dest = rng.randrange(stops), rng.randrange(stops)
                    if origin == dest:
                        continue
                    depart = 60 * rng.randrange(0, 26 * 60)
                    expected = oracle(model, origin, dest, depart, 180)
                    journey = planned(model, origin, dest, depart, 180)
                    self.assertEqual(journey.found, expected is not None)
                    if expected is not None:
                        self.assertEqual(journey.arrival, expected)
                        check_journey(model, journey, origin, dest, depart, 180)
                        answered += 1
        self.assertGreater(answered, 100)

    def test_degenerate_networks_give_a_clear_answer(self):
        empty = {"stops": [{"id": "A"}], "routes": []}
        self.assertFalse(plan(empty, "A", "A", "08:00").found is False)
        single_trip = {"stops": [{"id": "A"}, {"id": "B"}],
                       "routes": [{"id": "R", "stops": ["A", "B"],
                                   "trips": [{"id": "T", "times": ["08:00", "08:10"]}]}]}
        self.assertEqual(plan(single_trip, "A", "B", "07:00").arrival, 8 * 3600 + 600)
        self.assertFalse(plan(single_trip, "B", "A", "07:00").found)


class TestBigNetwork(unittest.TestCase):
    def test_sixty_thousand_trips_answered(self):
        model = big_model()
        network = network_of(model)
        trips = sum(len(trips) for _, _, trips in model["routes"])
        self.assertEqual(trips, 60000)
        timetable = Timetable(network)
        self.assertEqual(timetable.n_trips, 60000)
        # Stops 0..40 span routes 0..4 of the chain: reachable, needs changes.
        journey = plan(timetable, "S0", "S40", "08:00")
        self.assertTrue(journey.found)
        self.assertGreater(len(journey.legs), 1, "the chain needs several buses")
        check_journey(model, journey, 0, 40, 8 * 3600, 180)
        # Stop 1350 is 150 chained routes away: no service day can reach it.
        far = plan(timetable, "S0", "S1350", "08:00")
        self.assertFalse(far.found)
        self.assertIsNotNone(far.reason)


if __name__ == "__main__":
    unittest.main()
