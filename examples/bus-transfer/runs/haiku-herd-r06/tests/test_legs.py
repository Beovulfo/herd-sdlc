"""C3: the output names the buses to take and where to change. Legs are replayed against the feed."""

import json
import random
import re
import unittest

from tests.support import (HAND_FEED, HAND_TEXT, SHAPES, check_legs, make_feed, oracle, queries,
                           run_cli_feed, secs)


class HandCaseText(unittest.TestCase):
    def test_hand_case_text_output_matches_the_hand_solution(self):
        code, out, err = run_cli_feed(HAND_FEED, ["--from", "A", "--to", "D", "--depart", "08:00"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out, HAND_TEXT)


class LegsReplayOnRandomNetworks(unittest.TestCase):
    def test_json_legs_replay_against_the_feed(self):
        checked = 0
        for seed in range(120):
            shape = SHAPES[seed % len(SHAPES)]
            rng = random.Random(f"legs-{seed}")
            feed = make_feed(rng, shape)
            for start, dest, depart, mc in queries(rng, feed, 3):
                args = ["--from", start, "--to", dest, "--depart",
                        f"{depart // 3600:02d}:{depart % 3600 // 60:02d}:{depart % 60:02d}",
                        "--min-change", f"{mc / 60:g}", "--json"]
                code, out, err = run_cli_feed(feed, args)
                with self.subTest(seed=seed, shape=shape, start=start, dest=dest):
                    if code == 1:
                        self.assertIsNone(oracle(feed, start, dest, depart, mc))
                        continue
                    self.assertEqual(code, 0, err)
                    data = json.loads(out)
                    check_legs(self, feed, start, dest, depart, mc, data)
                    self.assertEqual(secs(data["arrival"]), oracle(feed, start, dest, depart, mc))
                    checked += 1
        self.assertGreater(checked, 50)


class TextLegsMatchJson(unittest.TestCase):
    def test_text_lines_show_the_same_legs_as_json(self):
        q = ["--from", "A", "--to", "D", "--depart", "08:00"]
        _, text, _ = run_cli_feed(HAND_FEED, q)
        _, js, _ = run_cli_feed(HAND_FEED, q + ["--json"])
        data = json.loads(js)
        legs = re.findall(r"^Leg (\d+): (\S+) (\S+) (\S+) -> (\S+) (\S+)$", text, re.M)
        self.assertEqual(len(legs), len(data["legs"]))
        for (num, route, board, depart, alight, arrive), leg in zip(legs, data["legs"]):
            self.assertEqual((route, board, depart, alight, arrive),
                             (leg["route"], leg["from"], leg["depart"], leg["to"], leg["arrive"]))
        changes = re.findall(r"^Change at (\S+)$", text, re.M)
        self.assertEqual(changes, data["changes"])


if __name__ == "__main__":
    unittest.main()
