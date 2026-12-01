"""C1 and C4: the planner's earliest arrival equals an independent oracle on random networks."""

import random
import unittest

from tests import support as S
import planner


class OracleTest(unittest.TestCase):
    def test_planner_matches_oracle_on_random_networks(self):
        rng = random.Random(1)
        checked = 0
        for shape in S.SHAPES:
            for _ in range(60):
                text = S.random_network_text(rng, shape)
                net = planner.parse_network(text)
                for _ in range(3):
                    origin, dest, depart, min_change = S.random_query(rng, net)
                    if origin == dest:
                        continue
                    journey = planner.plan(net, origin, dest, depart, min_change)
                    expected = S.oracle_dijkstra(net, origin, dest, depart, min_change)
                    got = None if journey is None else journey.arrival
                    self.assertEqual(got, expected,
                                     f"shape {shape}, {origin}->{dest} at {depart} mc {min_change}\n{text}")
                    checked += 1
        self.assertGreater(checked, 500)

    def test_same_stop_returns_departure(self):
        net = planner.parse_network("stop A Alpha\nstop B Beta\ntrip R1 A@08:00 B@08:10\n")
        journey = planner.plan(net, 0, 0, planner.parse_time("08:00"), 180)
        self.assertEqual(journey.arrival, planner.parse_time("08:00"))
        self.assertEqual(journey.legs, [])


if __name__ == "__main__":
    unittest.main()
