import random
import unittest

from busplanner import plan, parse_network
from tests.support import ladder, oracle, random_network, to_text


class AnyNetworkTests(unittest.TestCase):
    def assert_same_as_oracle(self, data, origin, dest, depart, minutes):
        network = parse_network(to_text(data))
        expected = oracle(data, origin, dest, depart, minutes * 60)
        journey = plan(network, origin, dest, depart, minutes)
        self.assertEqual(None if journey is None else journey.arrive, expected)

    def test_degenerate_networks(self):
        one_stop = {"stops": {"A": "A"}, "trips": []}
        self.assert_same_as_oracle(one_stop, "A", "A", 8 * 3600, 3)
        no_trips = {"stops": {"A": "A", "B": "B"}, "trips": []}
        self.assert_same_as_oracle(no_trips, "A", "B", 8 * 3600, 3)
        one_trip = {"stops": {"A": "A", "B": "B"}, "trips": [("T", "R", [("A", 8 * 3600), ("B", 8 * 3600 + 60)])]}
        self.assert_same_as_oracle(one_trip, "A", "B", 8 * 3600, 3)
        past_midnight = {"stops": {"A": "A", "B": "B"}, "trips": [("T", "R", [("A", 25 * 3600 + 600), ("B", 25 * 3600 + 900)])]}
        network = parse_network(to_text(past_midnight))
        journey = plan(network, "A", "B", "24:30", 3)
        self.assertEqual(journey.arrive, 25 * 3600 + 900)

    def test_disconnected_and_loops(self):
        data = {
            "stops": {"A": "A", "B": "B", "C": "C"},
            "trips": [
                ("T1", "R", [("A", 8 * 3600), ("B", 8 * 3600 + 60), ("A", 8 * 3600 + 120)]),
            ],
        }
        self.assert_same_as_oracle(data, "A", "B", 8 * 3600, 3)
        self.assert_same_as_oracle(data, "A", "C", 8 * 3600, 3)

    def test_random_shapes(self):
        rng = random.Random(7)
        for shape in ["line", "star", "grid", "random", "loop"]:
            for _ in range(20):
                data = random_network(rng, shape, rng.randint(2, 30))
                ids = list(data["stops"])
                for _ in range(5):
                    self.assert_same_as_oracle(
                        data, rng.choice(ids), rng.choice(ids), rng.randint(0, 26 * 3600), rng.choice([0, 3, 5]),
                    )

    def test_path_explosion_ladder(self):
        data = ladder(40)
        network = parse_network(to_text(data))
        journey = plan(network, "X0", "X40", "07:00", 3)
        self.assertEqual(journey.arrive, oracle(data, "X0", "X40", 7 * 3600, 180))
        self.assertIsNotNone(journey)

    def test_very_big_network_matches_oracle_in_a_sample(self):
        rng = random.Random(3)
        data = random_network(rng, "random", 300)
        for _ in range(3):
            ids = list(data["stops"])
            self.assert_same_as_oracle(data, rng.choice(ids), rng.choice(ids), 8 * 3600, 3)


if __name__ == "__main__":
    unittest.main()
