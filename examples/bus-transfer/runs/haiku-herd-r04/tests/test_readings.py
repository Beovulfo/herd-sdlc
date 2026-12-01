import itertools
import unittest

from tests.support import check_output, oracle, run_cli, write_temp

# Each entry input is generated from the task's readings, by code that calls no project code.
TIMES = {
    "HH:MM": lambda s: f"{s // 3600:02d}:{s % 3600 // 60:02d}",
    "HH:MM:SS": lambda s: f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}",
    "past midnight": lambda s: f"{s // 3600:02d}:{s % 3600 // 60:02d}",
}


def network_text(style, names, times_style):
    stops = [("A", "Central"), ("B", "Market"), ("C", "Hill")]
    lines = []
    for sid, name in stops:
        if names:
            lines.append(f"stop {sid} {name}")
        else:
            lines.append(f"stop {sid}")
    lines += ["route R1", "trip T1 A " + TIMES[times_style](25 * 3600 + 600) + " B " + TIMES[times_style](25 * 3600 + 1200) + " C " + TIMES[times_style](25 * 3600 + 1800)]
    return "\n".join(lines) + "\n"


class ReadingTests(unittest.TestCase):
    def test_every_reading_is_served(self):
        data = {
            "stops": {"A": "Central", "B": "Market", "C": "Hill"},
            "trips": [("T1", "R1", [("A", 25 * 3600 + 600), ("B", 25 * 3600 + 1200), ("C", 25 * 3600 + 1800)])],
        }
        departures = {
            "HH:MM": "24:30",
            "HH:MM:SS": "24:30:00",
            "H:MM": "24:30",
        }
        for names, times_style, (depart_style, depart_text), (endpoints, origin, dest) in itertools.product(
            [False, True],
            ["HH:MM", "HH:MM:SS", "past midnight"],
            departures.items(),
            [("ids", "A", "C"), ("names", "Central", "Hill")],
        ):
            if endpoints == "names" and not names:
                continue  # stops without names can only be asked for by id
            with self.subTest(names=names, times=times_style, depart=depart_style, endpoints=endpoints):
                path = write_temp(network_text("", names, times_style))
                result = run_cli([path, origin, dest, depart_text])
                self.assertEqual(result.returncode, 0, result.stderr)
                problems = check_output(data, result.stdout, "A", "C", 24 * 3600 + 1800, 3)
                self.assertNotIn("departure", " ".join(problems))
                self.assertEqual(problems, [], result.stdout)

    def test_worked_example_for_the_planner_readings(self):
        self.assertEqual(oracle({"stops": {}, "trips": []}, "A", "A", 100, 0), 100)


if __name__ == "__main__":
    unittest.main()
