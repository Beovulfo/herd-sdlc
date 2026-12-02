"""Attack recount: every printed time, leg and change gap is recomputed from the output with separate code."""

import random
import unittest

from tests import support as S
import planner


def network_legs(text):
    """Separate reader of the network text: route -> list of (stop, arrival, departure)."""
    trips = {}
    counter = 0
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0] == "trip":
            key = f"{parts[1]}#{counter}"
            counter += 1
            seq = []
            for tok in parts[2:]:
                stop, times = tok.split("@")
                arr, _, dep = times.partition("/")
                dep = dep or arr
                seq.append((stop, S.clock(arr), S.clock(dep)))
            trips[key] = (parts[1], seq)
    return trips


def check_printed(test, text, origin, dest, depart, min_change, lines):
    arrive, takes, changes = S.parse_output(lines)
    legs = network_legs(text)
    test.assertEqual(arrive[0], dest)
    arrival = S.clock(arrive[1])
    previous = None
    for k, (route, from_stop, dep, to_stop, arr) in enumerate(takes):
        dep_s, arr_s = S.clock(dep), S.clock(arr)
        matched = False
        for name, seq in legs.values():
            if name != route:
                continue
            for i, (s, _, d) in enumerate(seq):
                if s != from_stop or d != dep_s:
                    continue
                for j in range(i + 1, len(seq)):
                    if seq[j][0] == to_stop and seq[j][1] == arr_s:
                        matched = True
        test.assertTrue(matched, f"leg {route} {from_stop}->{to_stop} not in the network: {lines}")
        if previous is not None:
            test.assertEqual(changes[k - 1], previous[3])
            test.assertEqual(from_stop, previous[3])
            gap = dep_s - S.clock(previous[4])
            test.assertGreaterEqual(gap, min_change, f"change gap {gap} s < {min_change} s")
        previous = (route, from_stop, dep, to_stop, arr)
    if takes:
        test.assertEqual(arrival, S.clock(takes[-1][4]))
    test.assertEqual(arrive[0], dest)


class RecountTest(unittest.TestCase):
    def test_generated_networks_recounted(self):
        rng = random.Random(11)
        checked = 0
        for shape in S.SHAPES:
            for _ in range(40):
                text = S.random_network_text(rng, shape)
                net = planner.parse_network(text)
                for _ in range(3):
                    origin, dest, depart, min_change = S.random_query(rng, net)
                    if origin == dest:
                        continue
                    journey = planner.plan(net, origin, dest, depart, min_change)
                    if journey is None:
                        continue
                    lines = planner.format_journey(net, journey, dest)
                    check_printed(self, text, net.stop_ids[origin], net.stop_ids[dest],
                                  depart, min_change, lines)
                    checked += 1
        self.assertGreater(checked, 100)

    def test_collision_network_recounted_through_cli(self):
        text = ("stop X Central\nstop Y Central\nstop Z Zed\n"
                "trip R1 X@08:00 Z@08:10\ntrip R1 X@08:00/08:01 Z@08:10\n")
        result = S.run_cli_text(text, "X", "Z", "07:00")
        self.assertEqual(result.returncode, 0, result.stderr)
        check_printed(self, text, "X", "Z", 7 * 3600, 180, result.stdout.splitlines())


if __name__ == "__main__":
    unittest.main()
