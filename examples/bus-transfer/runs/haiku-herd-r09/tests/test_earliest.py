"""C1: the planner returns the earliest arrival, with valid rides and change points."""

import os
import random
import tempfile
import unittest

from tests.helpers import (SHAPES, Net, brute_earliest, check_output, cli,
                           fmt, net_text, random_net, random_queries)


class TestHandSolved(unittest.TestCase):
    def test_change_one_minute_too_short_takes_the_next_bus(self):
        # R2 at 08:11 is only 1 minute after R1 reaches B, so it is missed.
        net = Net(["A", "B", "C", "D"],
                  {"R1": ["A", "B", "C"], "R2": ["B", "D"], "R3": ["A", "D"]},
                  [("R1", [480, 490, 500]), ("R2", [491, 510]), ("R2", [493, 520]),
                   ("R3", [480, 570])])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "n.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(net_text(net))
            code, out, err = cli(path, "--from", "A", "--to", "D", "--depart", "08:00")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:40\nride R1 A 08:00 -> B 08:10\n"
                              "ride R2 B 08:13 -> D 08:40\n")

    def test_fast_connection_beats_slow_direct_trip(self):
        net = Net(["A", "B", "C"],
                  {"R1": ["A", "B"], "R2": ["B", "C"], "R3": ["A", "C"]},
                  [("R1", [480, 490]), ("R2", [495, 510]), ("R3", [480, 540])])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "n.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(net_text(net))
            code, out, err = cli(path, "--from", "A", "--to", "C", "--depart", "08:00")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 08:30\nride R1 A 08:00 -> B 08:10\n"
                              "ride R2 B 08:15 -> C 08:30\n")

    def test_waits_for_later_bus_when_departure_is_late(self):
        net = Net(["A", "B"], {"R": ["A", "B"]},
                  [("R", [480, 490]), ("R", [540, 552])])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "n.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(net_text(net))
            code, out, err = cli(path, "--from", "A", "--to", "B", "--depart", "08:01")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "arrive 09:12\nride R A 09:00 -> B 09:12\n")


class TestRandomAgainstBruteForce(unittest.TestCase):
    def test_random_networks_of_all_shapes(self):
        rng = random.Random(20260601)
        checked = 0
        with tempfile.TemporaryDirectory() as d:
            for case in range(300):
                shape = SHAPES[case % len(SHAPES)]
                net = random_net(rng, shape)
                path = os.path.join(d, f"net{case}.txt")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(net_text(net))
                hi = 1500 if shape == "overnight" else 720
                lo = 1300 if shape == "overnight" else 0
                for origin, dest, depart, mc in random_queries(rng, net, 2, depart_hi=hi):
                    depart = max(depart, lo)
                    expected = brute_earliest(net, origin, dest, depart, mc)
                    args = ["--from", origin, "--to", dest, "--depart", fmt(depart),
                            "--min-change", str(mc)]
                    code, out, err = cli(path, *args)
                    if expected is None:
                        self.assertEqual(code, 3, (shape, case, args, out, err))
                        self.assertEqual(out, "")
                    else:
                        self.assertEqual(code, 0, (shape, case, args, err))
                        check_output(net, origin, dest, depart, mc, out, expected)
                    checked += 1
        self.assertGreaterEqual(checked, 500)


if __name__ == "__main__":
    unittest.main()
