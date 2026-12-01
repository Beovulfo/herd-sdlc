"""C2: every change keeps at least the change time (default 3 minutes); no gap needed on the same bus."""

import json
import random
import unittest

from busplan.feed import feed_from_data
from busplan.planner import plan
from tests.support import (HAND_FEED, SHAPES, check_legs, make_feed, oracle, queries,
                           run_cli_feed, secs)

# Bus 1 reaches B at 08:10. Bus 2 leaves B at 08:13: a gap of exactly 3 minutes.
TWO_BUSES = {
    "stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Beta"}, {"id": "C", "name": "Gamma"}],
    "routes": [
        {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
        {"id": "R2", "stops": ["B", "C"], "trips": [["08:13", "08:20"]]},
    ],
}


def _second_bus_leaves_b_at(depart_b):
    feed = dict(TWO_BUSES)
    feed["routes"] = [TWO_BUSES["routes"][0],
                      {"id": "R2", "stops": ["B", "C"], "trips": [[depart_b, "08:20"]]}]
    return feed_from_data(feed)


class ExactLimit(unittest.TestCase):
    def test_gap_exactly_three_minutes_is_allowed(self):
        j = plan(feed_from_data(TWO_BUSES), "A", "C", secs("08:00"), 180)
        self.assertIsNotNone(j)
        self.assertEqual(j.changes, ("B",))

    def test_gap_one_minute_short_is_refused(self):
        self.assertIsNone(plan(_second_bus_leaves_b_at("08:12"), "A", "C", secs("08:00"), 180))

    def test_gap_one_minute_short_works_with_a_shorter_change_time(self):
        j = plan(_second_bus_leaves_b_at("08:12"), "A", "C", secs("08:00"), 120)
        self.assertIsNotNone(j)
        self.assertEqual(j.changes, ("B",))

    def test_ten_minute_change_time_refuses_three_minute_gap(self):
        self.assertIsNone(plan(feed_from_data(TWO_BUSES), "A", "C", secs("08:00"), 600))


class SameBusNeedsNoGap(unittest.TestCase):
    def test_staying_on_one_bus_needs_no_change_time(self):
        feed = {"stops": [{"id": s, "name": s} for s in "ABC"],
                "routes": [{"id": "R1", "stops": ["A", "B", "C"],
                            "trips": [["08:00", "08:05", "08:06"]]}]}
        j = plan(feed_from_data(feed), "A", "C", secs("08:00"), 600)
        self.assertIsNotNone(j)
        self.assertEqual(len(j.legs), 1)
        self.assertEqual(j.changes, ())


class CliChangeTime(unittest.TestCase):
    def test_cli_default_is_three_minutes_and_four_minutes_changes_the_answer(self):
        code, out, _ = run_cli_feed(HAND_FEED, ["--from", "A", "--to", "D", "--depart", "08:00"])
        self.assertEqual((code, out.splitlines()[0]), (0, "Arrive D 08:40:00"))
        code, out, _ = run_cli_feed(HAND_FEED, ["--from", "A", "--to", "D", "--depart", "08:00",
                                                "--min-change", "4"])
        self.assertEqual((code, out.splitlines()[0]), (0, "Arrive D 08:50:00"))


class RandomChangesKeepTheGap(unittest.TestCase):
    def test_every_change_keeps_the_gap_on_random_networks(self):
        for seed in range(150):
            shape = SHAPES[seed % len(SHAPES)]
            rng = random.Random(f"gap-{seed}")
            feed = make_feed(rng, shape)
            for start, dest, depart, mc in queries(rng, feed, 3):
                hh = f"{depart // 3600:02d}:{depart % 3600 // 60:02d}"
                code, out, err = run_cli_feed(feed, ["--from", start, "--to", dest, "--depart",
                                                     hh, "--min-change", f"{mc / 60:g}", "--json"])
                with self.subTest(seed=seed, shape=shape, start=start, dest=dest, mc=mc):
                    want = oracle(feed, start, dest, depart, mc)
                    if code == 1:
                        self.assertIsNone(want)
                        continue
                    self.assertEqual(code, 0, err)
                    data = json.loads(out)
                    check_legs(self, feed, start, dest, depart, mc, data)
                    self.assertEqual(secs(data["arrival"]), want)


if __name__ == "__main__":
    unittest.main()
