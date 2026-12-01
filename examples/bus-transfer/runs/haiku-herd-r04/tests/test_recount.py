import random
import unittest

from busplanner import plan
from tests.support import big_network, check_output, oracle, random_network, run_cli, to_text, write_temp, parse_output, seconds_of

GENERATED_CASES = 60


class RecountTests(unittest.TestCase):
    def test_printed_journeys_recount_from_the_timetable(self):
        rng = random.Random(21)
        found = 0
        for case in range(GENERATED_CASES):
            shape = ["line", "star", "grid", "random", "loop"][case % 5]
            data = random_network(rng, shape, rng.randint(3, 20))
            ids = list(data["stops"])
            origin, dest = rng.choice(ids), rng.choice(ids)
            depart = rng.randint(0, 26 * 3600)
            minutes = rng.choice([0, 2, 3])
            path = write_temp(to_text(data))
            depart_text = f"{depart // 3600:02d}:{depart % 3600 // 60:02d}:{depart % 60:02d}"
            result = run_cli([path, origin, dest, depart_text, "--min-transfer", str(minutes)])
            expected = oracle(data, origin, dest, depart, minutes * 60)
            if expected is None:
                self.assertEqual(result.returncode, 1, result.stderr)
                continue
            self.assertEqual(result.returncode, 0, result.stderr)
            problems = check_output(data, result.stdout, origin, dest, depart, minutes)
            self.assertEqual(problems, [], result.stdout)
            arrive, rides, changes = parse_output(result.stdout)
            self.assertEqual(seconds_of(arrive), expected)
            found += 1
        self.assertGreater(found, 10)

    def test_recount_on_collision_input(self):
        text = "stop M1 Market\nstop M2 Market\nstop X\nroute R\ntrip T1 X 08:00 M1 08:10\nroute S\ntrip T2 M1 08:13 M2 08:20\n"
        data = {
            "stops": {"M1": "Market", "M2": "Market", "X": "X"},
            "trips": [("T1", "R", [("X", 8 * 3600), ("M1", 8 * 3600 + 600)]),
                      ("T2", "S", [("M1", 8 * 3600 + 780), ("M2", 8 * 3600 + 1200)])],
        }
        result = run_cli([write_temp(text), "X", "M2", "08:00"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(check_output(data, result.stdout, "X", "M2", 8 * 3600, 3), [])

    def test_recount_on_big_network_sample(self):
        data = big_network(random.Random(5), stops_count=400, trips_count=2000, stops_per_trip=12)
        network_text = to_text(data)
        path = write_temp(network_text)
        result = run_cli([path, "S0", "S399", "06:00"])
        self.assertIn(result.returncode, (0, 1), result.stderr)
        if result.returncode == 0:
            self.assertEqual(check_output(data, result.stdout, "S0", "S399", 6 * 3600, 3), [])
            journey = plan(__import__("busplanner").load_network(path), "S0", "S399", "06:00", 3)
            self.assertEqual(journey.arrive, seconds_of(parse_output(result.stdout)[0]))


if __name__ == "__main__":
    unittest.main()
