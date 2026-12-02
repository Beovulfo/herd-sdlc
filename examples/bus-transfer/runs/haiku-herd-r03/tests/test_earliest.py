"""C1: earliest arrival equals a brute-force optimum; legs are real rides."""

import random
import unittest

from tests.helpers import check_journey, oracle, planned, random_model

DEFAULT_MIN = 180


class TestEarliestArrival(unittest.TestCase):
    def test_matches_oracle_on_300_random_networks(self):
        checked = 0
        for seed in range(300):
            rng = random.Random(seed)
            n_stops = rng.randint(2, 8)
            model = random_model(rng, n_stops, rng.randint(1, 5), 6, 3,
                                 overnight=seed % 5 == 0)
            for _ in range(8):
                origin, dest = rng.randrange(n_stops), rng.randrange(n_stops)
                if origin == dest:
                    continue
                depart = 60 * rng.randrange(0, 26 * 60)
                minimum = rng.choice([0, 60, DEFAULT_MIN])
                expected = oracle(model, origin, dest, depart, minimum)
                journey = planned(model, origin, dest, depart, minimum)
                context = f"seed {seed} {origin}->{dest} at {depart} min {minimum}"
                self.assertEqual(journey.found, expected is not None, context)
                if expected is None:
                    continue
                self.assertEqual(journey.arrival, expected, context)
                check_journey(model, journey, origin, dest, depart, minimum)
                checked += 1
        self.assertGreater(checked, 300)

    def test_legs_name_trip_board_and_alight(self):
        rng = random.Random(7)
        model = random_model(rng, 4, 3, 4, 2)
        for origin in range(4):
            for dest in range(4):
                if origin == dest:
                    continue
                journey = planned(model, origin, dest, 0, DEFAULT_MIN)
                if journey.found:
                    for leg in journey.legs:
                        self.assertTrue(leg.route and leg.trip)
                        self.assertTrue(leg.board and leg.alight)
                        self.assertLessEqual(leg.board_time, leg.alight_time)


if __name__ == "__main__":
    unittest.main()
