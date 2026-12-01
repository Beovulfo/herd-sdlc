import random
import unittest

from busplanner import BadInput, parse_network, plan
from tests.support import oracle, random_network, to_text


class RefusalTests(unittest.TestCase):
    def test_refused_inputs_are_really_bad(self):
        # Every refusal the program makes is confirmed by a plain check on the data.
        rng = random.Random(31)
        for shape in ["line", "star", "grid", "random", "loop"]:
            for _ in range(15):
                data = random_network(rng, shape, rng.randint(2, 15))
                network = parse_network(to_text(data))
                ids = list(data["stops"])
                for _ in range(6):
                    origin, dest = rng.choice(ids), rng.choice(ids)
                    depart = rng.randint(0, 26 * 3600)
                    try:
                        journey = plan(network, origin, dest, depart, 3)
                    except BadInput as error:
                        self.fail(f"a valid query was refused: {error}")
                    expected = oracle(data, origin, dest, depart, 180)
                    self.assertEqual(None if journey is None else journey.arrive, expected)

    def test_refusals_for_bad_queries(self):
        network = parse_network("stop A Central\nstop B Central\nstop C\nroute R\ntrip T1 A 08:00 C 08:10\n")
        with self.assertRaises(BadInput):
            plan(network, "Central", "C", "08:00", 3)  # shared name
        with self.assertRaises(BadInput):
            plan(network, "A", "Q", "08:00", 3)  # unknown stop
        with self.assertRaises(BadInput):
            plan(network, "A", "C", "8 o'clock", 3)  # bad time
        with self.assertRaises(BadInput):
            plan(network, "A", "C", "08:00", -1)  # negative minimum

    def test_stop_twice_in_a_loop_route_is_not_refused(self):
        network = parse_network("stop A\nstop B\nroute R\ntrip T1 A 08:00 B 08:10 A 08:20\n")
        journey = plan(network, "B", "A", "08:00", 3)
        self.assertEqual(journey.arrive, 8 * 3600 + 1200)

    def test_stop_without_trips_is_not_refused(self):
        network = parse_network("stop A\nstop B\nstop C\nroute R\ntrip T1 A 08:00 B 08:10\n")
        self.assertIsNone(plan(network, "A", "C", "08:00", 3))


if __name__ == "__main__":
    unittest.main()
