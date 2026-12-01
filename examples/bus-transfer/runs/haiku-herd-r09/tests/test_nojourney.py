"""C3: when no journey is possible, the planner says so clearly (exit 3, empty stdout)."""

import os
import random
import tempfile
import unittest

from tests.helpers import (SHAPES, Net, brute_earliest, cli, fmt, net_text,
                           random_net, random_queries)


def _run(net, *args):
    d = tempfile.TemporaryDirectory()
    path = os.path.join(d.name, "net.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(net_text(net))
    try:
        return cli(path, *args)
    finally:
        d.cleanup()


class TestNoJourney(unittest.TestCase):
    def assertNoJourney(self, code, out, err, origin, dest, depart):
        self.assertEqual(code, 3, err)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("no journey:"), err)
        self.assertIn(origin, err)
        self.assertIn(dest, err)
        self.assertIn(depart, err)
        self.assertEqual(len(err.splitlines()), 1, err)

    def test_disconnected_stops(self):
        net = Net(["A", "B", "D"], {"R": ["A", "B"]}, [("R", [480, 490])])
        code, out, err = _run(net, "--from", "A", "--to", "D", "--depart", "08:00")
        self.assertNoJourney(code, out, err, "A", "D", "08:00")

    def test_too_late_to_catch_any_bus(self):
        net = Net(["A", "B"], {"R": ["A", "B"]}, [("R", [420, 430])])
        code, out, err = _run(net, "--from", "A", "--to", "B", "--depart", "08:00")
        self.assertNoJourney(code, out, err, "A", "B", "08:00")

    def test_wrong_direction_only(self):
        net = Net(["A", "B"], {"R": ["B", "A"]}, [("R", [480, 490])])
        code, out, err = _run(net, "--from", "A", "--to", "B", "--depart", "08:00")
        self.assertNoJourney(code, out, err, "A", "B", "08:00")

    def test_change_too_short_is_no_journey(self):
        net = Net(["A", "B", "D"], {"R1": ["A", "B"], "R2": ["B", "D"]},
                  [("R1", [480, 490]), ("R2", [492, 520])])
        code, out, err = _run(net, "--from", "A", "--to", "D", "--depart", "08:00")
        self.assertNoJourney(code, out, err, "A", "D", "08:00")

    def test_random_unreachable_queries_exit_3_and_reachable_exit_0(self):
        rng = random.Random(77)
        checked = 0
        for case in range(200):
            shape = SHAPES[case % len(SHAPES)]
            net = random_net(rng, shape)
            hi, lo = (1500, 1300) if shape == "overnight" else (720, 0)
            for origin, dest, depart, mc in random_queries(rng, net, 2, depart_hi=hi):
                depart = max(depart, lo)
                expected = brute_earliest(net, origin, dest, depart, mc)
                code, out, err = _run(net, "--from", origin, "--to", dest,
                                      "--depart", fmt(depart), "--min-change", str(mc))
                if expected is None and origin != dest:
                    self.assertNoJourney(code, out, err, origin, dest, fmt(depart))
                else:
                    self.assertEqual(code, 0, (shape, case, err))
                checked += 1
        self.assertGreaterEqual(checked, 300)


if __name__ == "__main__":
    unittest.main()
