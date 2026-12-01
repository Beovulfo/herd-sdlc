"""Attack recount: arrival, waits and leg times recomputed from the printed output with separate parsing."""
import json
import random
import re
import unittest

from tests.test_collision import PARALLEL, SAME_NAME
from tests.test_support import SHAPES, cli_on, gen_network, hms, oracle, random_queries


def parse_clock(text):
    """Separate parser: H:MM or HH:MM:SS to seconds."""
    bits = [int(x) for x in text.split(":")]
    return bits[0] * 3600 + bits[1] * 60 + (bits[2] if len(bits) == 3 else 0)


def clock(seconds):
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}" + (f":{s:02d}" if s else "")


def parse_printed(lines):
    """Rebuild legs, waits and arrival from text lines only."""
    depart = re.fullmatch(r"Depart (\S+) at (\S+)", lines[0])
    arrive = re.fullmatch(r"Arrive (\S+) at (\S+)", lines[-1])
    legs, waits = [], []
    for line in lines[1:-1]:
        take = re.fullmatch(r"Take (\S+) from (\S+) at (\S+) to (\S+) at (\S+)", line)
        change = re.fullmatch(r"Change at (\S+) \(wait (\d+) min(?: (\d+) s)?\)", line)
        if take:
            legs.append({"route": take.group(1), "from": take.group(2), "board": parse_clock(take.group(3)),
                         "to": take.group(4), "alight": parse_clock(take.group(5))})
        elif change:
            waits.append((change.group(1), int(change.group(2)) * 60 + int(change.group(3) or 0)))
        else:
            raise AssertionError(f"unexpected line {line!r}")
    return depart, arrive, legs, waits


def check_printed(tc, raw, start, dest, stdout):
    """Recount the journey from the printed text against the timetable; return the printed arrival."""
    lines = stdout.splitlines()
    depart, arrive, legs, waits = parse_printed(lines)
    tc.assertEqual(depart.group(1), start)
    tc.assertEqual(arrive.group(1), dest)
    tc.assertTrue(legs, stdout)
    tc.assertEqual(legs[0]["from"], start)
    tc.assertEqual(legs[0]["board"], parse_clock(depart.group(2)))
    tc.assertEqual(legs[-1]["to"], dest)
    tc.assertEqual(legs[-1]["alight"], parse_clock(arrive.group(2)))
    tc.assertEqual(len(waits), len(legs) - 1)
    timetable = [(r["id"], r["stops"], t["times"]) for r in raw["routes"] for t in r["trips"]]
    for i, leg in enumerate(legs):
        tc.assertLessEqual(leg["board"], leg["alight"])
        ok = False
        for rid, stops, times in timetable:
            if rid != leg["route"]:
                continue
            seq = [(s, parse_clock(t)) for s, t in zip(stops, times) if t is not None]
            if (leg["from"], leg["board"]) in seq:
                rest = seq[seq.index((leg["from"], leg["board"])) + 1:]
                if (leg["to"], leg["alight"]) in rest:
                    ok = True
                    break
        tc.assertTrue(ok, f"leg {leg} is not printed from the timetable")
        if i:
            prev = legs[i - 1]
            tc.assertEqual(prev["to"], leg["from"])
            wait_stop, wait = waits[i - 1]
            tc.assertEqual(wait_stop, leg["from"])
            tc.assertEqual(wait, leg["board"] - prev["alight"])
            tc.assertGreaterEqual(wait, 180)
    return parse_clock(arrive.group(2))


class Recount(unittest.TestCase):
    def test_generated_outputs_recount_to_the_same_numbers(self):
        rng = random.Random(99)
        journeys = 0
        for shape in SHAPES:
            for _ in range(4):
                raw = gen_network(rng, shape)
                for start, dest, dep, _mc in random_queries(rng, raw, 4):
                    proc = cli_on(raw, [start, dest, clock(dep)])
                    if proc.returncode == 3:
                        continue
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    if start == dest:
                        continue
                    arrival = check_printed(self, raw, start, dest, proc.stdout)
                    self.assertEqual(arrival, oracle(raw, start, dest, dep, 180))
                    journeys += 1
        self.assertGreater(journeys, 10)

    def test_json_numbers_match_recounted_text(self):
        text = cli_on(PARALLEL, ["A", "C", "07:00"]).stdout
        got = json.loads(cli_on(PARALLEL, ["A", "C", "07:00"], json_out=True).stdout)
        arrival = check_printed(self, PARALLEL, "A", "C", text)
        self.assertEqual(parse_clock(got["arrival"]), arrival)
        self.assertEqual(parse_clock(got["departure"]), parse_clock(parse_printed(text.splitlines())[0].group(2)))

    def test_collision_input_recounts(self):
        proc = cli_on(SAME_NAME, ["C1", "B", "07:30"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(check_printed(self, SAME_NAME, "C1", "B", proc.stdout), hms("08:10"))


if __name__ == "__main__":
    unittest.main()
