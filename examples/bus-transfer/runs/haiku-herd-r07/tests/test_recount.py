"""Attack recount: every printed time, leg and the arrival is re-checked against the timetable
by a separate parser (tests.support.check_output), and the arrival against the brute-force oracle.
Covers generated networks and the collision inputs."""

import random
import unittest

from tests import support as S


class TestRecount(unittest.TestCase):
    def test_generated_networks_recount(self):
        rng = random.Random(31)
        journeys = 0
        for shape in S.SHAPES:
            for _ in range(10):
                model = S.gen_model(rng, shape, frequency_share=0.3)
                routes = S.expand(model)
                src, dst = rng.sample(model["stops"], 2)
                depart = rng.randrange(300, 1400)
                expected = S.oracle(routes, src, dst, depart, 3)
                code, out, err = S.run_doc(S.to_doc(rng, model, src, dst, depart, readable=True))
                if expected is None:
                    continue
                self.assertEqual(code, 0, err)
                self.assertEqual(S.check_output(out, routes, src, dst, depart, 3), expected, out)
                journeys += 1
        self.assertGreater(journeys, 15)

    def test_duplicate_times_recount(self):
        # Every route has the same times at the same stops: many equal-time choices.
        # Minutes: 08:00 = 480.
        model_routes = [
            {"id": "R1", "stops": ["A", "B", "C"], "trips": [[480, 485, 490]] * 2},
            {"id": "R2", "stops": ["A", "B", "C"], "trips": [[480, 485, 490]] * 2},
            {"id": "R3", "stops": ["C", "D"], "trips": [[493, 500]]},
        ]
        doc = {"stops": ["A", "B", "C", "D"],
               "routes": [{"id": r["id"], "stops": r["stops"],
                           "trips": [[S.hm(t) for t in trip] for trip in r["trips"]]} for r in model_routes],
               "query": {"from": "A", "to": "D", "depart": "07:59"}}
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 0, err)
        self.assertEqual(S.check_output(out, model_routes, "A", "D", 7 * 60 + 59, 3), 8 * 60 + 20)
        self.assertEqual(S.oracle(model_routes, "A", "D", 7 * 60 + 59, 3), 8 * 60 + 20)


if __name__ == "__main__":
    unittest.main()
