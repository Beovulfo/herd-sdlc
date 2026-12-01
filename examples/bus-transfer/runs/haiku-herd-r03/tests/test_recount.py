"""Every number the CLI prints is recomputed here from its own output, with separate code."""

import json
import os
import random
import tempfile
import unittest

from tests.helpers import network_of, oracle, random_model, run_cli, write_json


def seconds(text):
    """Parse HH:MM or HH:MM:SS with code separate from the planner."""
    parts = [int(p) for p in text.split(":")]
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


class TestRecount(unittest.TestCase):
    def check_output(self, data, origin, dest, depart, minimum_seconds):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            write_json(path, data)
            result = run_cli(path, origin, dest, depart, "--json")
        finally:
            os.remove(path)
        self.assertIn(result.returncode, (0, 2), result.stderr)
        output = json.loads(result.stdout)
        if not output["found"]:
            self.assertEqual(result.returncode, 2)
            return None
        legs = output["legs"]
        self.assertEqual(result.returncode, 0)
        self.assertEqual(output["arrival"], legs[-1]["alight_time"])
        self.assertEqual(output["changes"], [leg["alight"] for leg in legs[:-1]])
        self.assertEqual(seconds(output["arrival"]), seconds(legs[-1]["alight_time"]))
        for leg in legs:
            self.assertLessEqual(seconds(leg["board_time"]), seconds(leg["alight_time"]))
        for before, after in zip(legs, legs[1:]):
            self.assertEqual(before["alight"], after["board"])
            gap = seconds(after["board_time"]) - seconds(before["alight_time"])
            self.assertGreaterEqual(gap, minimum_seconds)
        self.assertGreaterEqual(seconds(legs[0]["board_time"]), seconds(depart))
        return seconds(output["arrival"])

    def test_random_networks_recount_and_match_oracle(self):
        rng = random.Random(99)
        for seed in range(40):
            model = random_model(rng, 5, 3, 5, 3)
            data = network_of(model)
            origin, dest = rng.sample(range(5), 2)
            depart = 60 * rng.randrange(0, 20 * 60)
            text = f"{depart // 3600:02d}:{depart % 3600 // 60:02d}"
            arrival = self.check_output(data, f"S{origin}", f"S{dest}", text, 180)
            expected = oracle(model, origin, dest, depart, 180)
            self.assertEqual(arrival, expected, f"seed {seed}")

    def test_collision_input_recounts(self):
        data = {"stops": [{"id": "X1", "name": "Central"}, {"id": "X2", "name": "Central"},
                          {"id": "Y", "name": "Yard"}],
                "routes": [{"id": "R", "stops": ["X2", "Y"],
                            "trips": [{"id": "T", "times": ["08:00", "08:10"]}]}]}
        self.assertEqual(self.check_output(data, "X2", "Y", "07:00", 180), 8 * 3600 + 600)


if __name__ == "__main__":
    unittest.main()
