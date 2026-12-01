"""C2: the journey lists each bus, its stops and times, and where to change; the legs chain."""

import random
import unittest

from tests import support as S
import planner


class OutputTest(unittest.TestCase):
    def check_lines(self, net, origin, dest, depart, min_change, lines):
        arrive, takes, changes = S.parse_output(lines)
        self.assertEqual(arrive[0], net.stop_ids[dest])
        self.assertEqual(len(takes), len(changes) + 1 if takes else 0)
        previous_to = None
        for k, (route, from_stop, dep, to_stop, arr) in enumerate(takes):
            if k > 0:
                self.assertEqual(changes[k - 1], previous_to)
                self.assertEqual(from_stop, previous_to)
            self.assertLessEqual(S.clock(dep), S.clock(arr))
            previous_to = to_stop
        if takes:
            self.assertEqual(previous_to, net.stop_ids[dest])
            self.assertEqual(arrive[1], takes[-1][4])

    def test_example_layout(self):
        net = planner.parse_network(S_HAND)
        journey = planner.plan(net, net.stop_index["A"], net.stop_index["C"],
                               planner.parse_time("08:00"), 180)
        lines = planner.format_journey(net, journey, net.stop_index["C"])
        self.assertEqual(lines[0], "Arrive C at 08:40")
        self.assertEqual(lines[1], "Take R1 from A at 08:00 to B at 08:10")
        self.assertEqual(lines[2], "Change at B")
        self.assertEqual(lines[3], "Take R3 from B at 08:13 to C at 08:40")
        self.check_lines(net, net.stop_index["A"], net.stop_index["C"], 0, 180, lines)

    def test_generated_networks_chain_legally(self):
        rng = random.Random(7)
        found = 0
        for shape in S.SHAPES:
            for _ in range(40):
                net = planner.parse_network(S.random_network_text(rng, shape))
                for _ in range(3):
                    origin, dest, depart, min_change = S.random_query(rng, net)
                    if origin == dest:
                        continue
                    journey = planner.plan(net, origin, dest, depart, min_change)
                    if journey is None:
                        continue
                    lines = planner.format_journey(net, journey, dest)
                    self.check_lines(net, origin, dest, depart, min_change, lines)
                    found += 1
        self.assertGreater(found, 100)


S_HAND = """stop A Alpha
stop B Beta
stop C Gamma
stop D Delta
trip R1 A@08:00 B@08:10
trip R2 B@08:12 C@08:30
trip R3 B@08:13 C@08:40
trip R4 A@08:05 D@08:20 C@09:00
"""

if __name__ == "__main__":
    unittest.main()
