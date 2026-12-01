"""C1: the journey found arrives earliest, with the buses and the change points."""

import random
import unittest

from tests import support as S

HAND_DOC = {
    "min_transfer_min": 3,
    "stops": ["A", "B", "C"],
    "routes": [
        {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
        {"id": "R2", "stops": ["B", "C"], "trips": [["08:12", "08:20"], ["08:15", "08:25"]]},
        {"id": "R3", "stops": ["A", "C"], "trips": [["08:00", "08:40"]]},
    ],
    "query": {"from": "A", "to": "C", "depart": "08:00"},
}

HAND_OUT = (
    "depart 08:00 from A\n"
    "board R1 at A 08:00\n"
    "alight R1 at B 08:10\n"
    "board R2 at B 08:15\n"
    "alight R2 at C 08:25\n"
    "arrive C 08:25\n"
)


class TestEarliest(unittest.TestCase):
    def test_hand_case_exact_output(self):
        code, out, err = S.run_doc(HAND_DOC)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, HAND_OUT)

    def test_random_networks_match_oracle(self):
        rng = random.Random(1)
        checked = 0
        for shape in S.SHAPES:
            for _ in range(20):
                model = S.gen_model(rng, shape, frequency_share=0.3)
                routes = S.expand(model)
                for _ in range(2):
                    src, dst = rng.sample(model["stops"], 2)
                    depart = rng.randrange(300, 1400)
                    expected = S.oracle(routes, src, dst, depart, 3)
                    code, out, err = S.run_doc(S.to_doc(rng, model, src, dst, depart))
                    if expected is None:
                        self.assertEqual(code, 1, f"{shape}: expected no journey, got {out!r}")
                        continue
                    self.assertEqual(code, 0, f"{shape}: {err}")
                    arrival = S.check_output(out, routes, src, dst, depart, 3)
                    self.assertEqual(arrival, expected, f"{shape} {src}->{dst} at {depart}:\n{out}")
                    checked += 1
        self.assertGreater(checked, 50)


if __name__ == "__main__":
    unittest.main()
