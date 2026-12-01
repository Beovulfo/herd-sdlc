"""Attack refusal: every no-journey verdict is confirmed by a plain search; nothing reachable is refused."""
import random
import unittest

from tests.test_support import SHAPES, cli_on, gen_network, load_planner, oracle, random_queries


def clock(seconds):
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}" + (f":{s:02d}" if s else "")


class Refusals(unittest.TestCase):
    def test_no_journey_verdicts_match_plain_search(self):
        planner = load_planner()
        rng = random.Random(4242)
        refused = served = 0
        for shape in SHAPES:
            for _ in range(30):
                raw = gen_network(rng, shape)
                net = planner.build_network(raw)
                for start, dest, dep, mc in random_queries(rng, raw, 4):
                    truth = oracle(raw, start, dest, dep, mc)
                    res = planner.find_journey(net, start, dest, dep, mc)
                    if truth is None:
                        self.assertIsNone(res, f"{shape} {start}->{dest} {dep}: served what cannot be reached")
                        refused += 1
                    else:
                        self.assertIsNotNone(res, f"{shape} {start}->{dest} {dep}: refused a reachable stop")
                        self.assertEqual(res["arrival"], truth)
                        served += 1
        self.assertGreater(refused, 20)
        self.assertGreater(served, 100)

    def test_cli_exit_three_only_when_plain_search_finds_nothing(self):
        rng = random.Random(77)
        for shape in ["line", "star", "disconnected", "degenerate", "midnight"]:
            raw = gen_network(rng, shape)
            for start, dest, dep, _mc in random_queries(rng, raw, 3):
                proc = cli_on(raw, [start, dest, clock(dep)])
                truth = oracle(raw, start, dest, dep, 180)
                if truth is None:
                    self.assertEqual(proc.returncode, 0 if start == dest else 3, proc.stdout + proc.stderr)
                else:
                    self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_unknown_stop_refused_as_bad_input_not_no_journey(self):
        raw = gen_network(random.Random(5), "line", size=4)
        proc = cli_on(raw, ["S0", "NOSUCH", "08:00"])
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("No journey", proc.stdout)


if __name__ == "__main__":
    unittest.main()
