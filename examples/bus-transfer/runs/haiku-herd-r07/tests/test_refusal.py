"""Attack refusal: every refusal is confirmed by a plain search, and nothing reachable is refused.
The plain search is tests.support.oracle; it never reads the planner's code."""

import random
import unittest

from tests import support as S


class TestRefusal(unittest.TestCase):
    def test_every_refusal_is_confirmed_and_nothing_reachable_is_refused(self):
        rng = random.Random(41)
        refusals = 0
        served = 0
        for shape in S.SHAPES:
            for _ in range(15):
                model = S.gen_model(rng, shape, frequency_share=0.2)
                routes = S.expand(model)
                for _ in range(3):
                    src, dst = rng.sample(model["stops"], 2)
                    depart = rng.choice([rng.randrange(0, 1440), rng.randrange(1440, 1700)])
                    expected = S.oracle(routes, src, dst, depart, 3)
                    code, out, err = S.run_doc(S.to_doc(rng, model, src, dst, depart))
                    if expected is None:
                        refusals += 1
                        self.assertEqual(code, 1, f"served an unreachable trip: {out}")
                        self.assertNotIn("Traceback", err)
                    else:
                        served += 1
                        self.assertEqual(code, 0, f"refused a reachable trip ({shape}): {err}")
        self.assertGreater(refusals, 10)
        self.assertGreater(served, 10)

    def test_reachable_only_after_change_time_is_refused(self):
        routes = [
            {"id": "R1", "stops": ["A", "B"], "trips": [[480, 490]]},
            {"id": "R2", "stops": ["B", "C"], "trips": [[492, 500]]},
        ]
        self.assertIsNone(S.oracle(routes, "A", "C", 480, 3))
        doc = {"stops": ["A", "B", "C"],
               "routes": [{"id": r["id"], "stops": r["stops"],
                           "trips": [[S.hm(t) for t in trip] for trip in r["trips"]]} for r in routes],
               "query": {"from": "A", "to": "C", "depart": "08:00"}}
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 1, out)


if __name__ == "__main__":
    unittest.main()
