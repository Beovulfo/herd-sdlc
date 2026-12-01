"""Attack refusal: every 'No journey possible' is confirmed by a separate search, and every reachable pair is served."""

import random
import unittest

from tests import support as S
import planner


class RefusalTest(unittest.TestCase):
    def test_refusals_agree_with_relaxation_search(self):
        rng = random.Random(23)
        refused = served = 0
        for shape in S.SHAPES:
            for _ in range(60):
                text = S.random_network_text(rng, shape)
                net = planner.parse_network(text)
                for _ in range(4):
                    origin, dest, depart, min_change = S.random_query(rng, net)
                    if origin == dest:
                        continue
                    journey = planner.plan(net, origin, dest, depart, min_change)
                    expected = S.relaxation_earliest(net, origin, dest, depart, min_change)
                    if journey is None:
                        self.assertIsNone(expected, f"refused but reachable:\n{text}")
                        refused += 1
                    else:
                        self.assertEqual(journey.arrival, expected, f"served wrong:\n{text}")
                        served += 1
        self.assertGreater(refused, 20)
        self.assertGreater(served, 100)


if __name__ == "__main__":
    unittest.main()
