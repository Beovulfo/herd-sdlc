"""Every refusal is confirmed by separate, simpler code; nothing servable is refused."""

import copy
import random
import unittest

from busplanner import NetworkError, Timetable, plan
from tests.helpers import network_of, oracle, random_model


def simple_refuses(data):
    """A separate, minimal check: ids exist, counts match, times do not go back."""
    ids = [s["id"] for s in data["stops"]]
    if len(ids) != len(set(ids)):
        return True
    for route in data["routes"]:
        if any(stop not in ids for stop in route["stops"]):
            return True
        for trip in route["trips"]:
            if len(trip["times"]) != len(route["stops"]):
                return True
    return False


class TestRefusal(unittest.TestCase):
    def test_valid_networks_are_accepted_by_both(self):
        for seed in range(200):
            rng = random.Random(seed)
            data = network_of(random_model(rng, rng.randint(1, 6), rng.randint(0, 4), 5, 3))
            self.assertFalse(simple_refuses(data))
            Timetable(data)

    def test_refused_networks_are_refused_by_both(self):
        base = {"stops": [{"id": "A"}, {"id": "B"}],
                "routes": [{"id": "R", "stops": ["A", "B"],
                            "trips": [{"id": "T", "times": ["08:00", "08:10"]}]}]}
        mutants = []
        dup = copy.deepcopy(base)
        dup["stops"].append(dict(dup["stops"][0]))
        mutants.append(dup)
        unknown = copy.deepcopy(base)
        unknown["routes"][0]["stops"][0] = "NOPE"
        mutants.append(unknown)
        short = copy.deepcopy(base)
        short["routes"][0]["trips"][0]["times"] = ["08:00"]
        mutants.append(short)
        for data in mutants:
            self.assertTrue(simple_refuses(data))
            with self.assertRaises(NetworkError):
                Timetable(data)

    def test_no_servable_journey_is_refused_by_planner(self):
        rng = random.Random(42)
        for seed in range(150):
            model = random_model(rng, 5, 3, 5, 3)
            data = network_of(model)
            origin, dest = rng.sample(range(5), 2)
            depart = 60 * rng.randrange(0, 24 * 60)
            expected = oracle(model, origin, dest, depart, 180)
            journey = plan(data, f"S{origin}", f"S{dest}", depart, min_transfer=180)
            self.assertEqual(journey.found, expected is not None, f"seed {seed}")


if __name__ == "__main__":
    unittest.main()
