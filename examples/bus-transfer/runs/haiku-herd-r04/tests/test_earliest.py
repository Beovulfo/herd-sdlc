import random
import unittest

from busplanner import plan, parse_network
from tests.support import check_output, clock, oracle, random_network, to_text

SHAPES = ["line", "star", "grid", "random", "loop"]


class EarliestTests(unittest.TestCase):
    def test_matches_oracle_on_random_networks(self):
        rng = random.Random(1)
        checked = 0
        for shape in SHAPES:
            for _ in range(25):
                data = random_network(rng, shape, rng.randint(2, 14))
                network = parse_network(to_text(data))
                ids = list(data["stops"])
                for _ in range(8):
                    origin, dest = rng.choice(ids), rng.choice(ids)
                    depart = rng.randint(0, 26 * 3600)
                    minutes = rng.choice([0, 1, 2, 3, 5])
                    expected = oracle(data, origin, dest, depart, minutes * 60)
                    journey = plan(network, origin, dest, depart, minutes)
                    got = None if journey is None else journey.arrive
                    self.assertEqual(got, expected, (shape, origin, dest, depart, minutes))
                    if journey is not None and origin != dest:
                        self.assertEqual(
                            check_output_from_journey(data, journey, minutes), [],
                        )
                    checked += 1
        self.assertGreater(checked, 900)

    def test_earliest_not_first_bus(self):
        text = "stop A\nstop B\nstop C\nroute R\ntrip slow A 08:00 B 09:00\nroute S\ntrip fast A 08:30 C 08:40\ntrip early A 08:05 B 08:10\n"
        journey = plan(parse_network(text), "A", "B", "08:00", 3)
        self.assertEqual(journey.arrive, 8 * 3600 + 600)
        self.assertEqual([leg.trip for leg in journey.legs], ["early"])


def check_output_from_journey(data, journey, minutes):
    lines = [f"arrive {clock(journey.arrive)}"]
    for number, leg in enumerate(journey.legs):
        if number:
            lines.append(f"change at {leg.board_stop}")
        lines.append(
            f"ride {leg.route} {leg.trip} {leg.board_stop} {clock(leg.board_time)}"
            f" -> {leg.alight_stop} {clock(leg.alight_time)}"
        )
    return check_output(data, "\n".join(lines) + "\n", journey.origin, journey.destination, journey.depart, minutes)


if __name__ == "__main__":
    unittest.main()
