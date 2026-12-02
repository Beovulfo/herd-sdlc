"""C3: a journey that is not possible is reported clearly: one message on stderr, exit 1."""

import random
import unittest

from tests import support as S


def assert_clear_refusal(test, code, out, err):
    test.assertEqual(code, 1, f"exit {code}, stdout {out!r}, stderr {err!r}")
    test.assertEqual(out, "")
    test.assertNotIn("Traceback", err)
    lines = err.strip("\n").split("\n")
    test.assertEqual(len(lines), 1, err)
    test.assertTrue(lines[0].startswith("no journey:"), err)


class TestImpossible(unittest.TestCase):
    def test_disconnected_stop(self):
        d = {
            "stops": ["A", "B", "C", "D"],
            "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
            "query": {"from": "A", "to": "D", "depart": "08:00"},
        }
        assert_clear_refusal(self, *S.run_doc(d))

    def test_too_late(self):
        d = {
            "stops": ["A", "B"],
            "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
            "query": {"from": "A", "to": "B", "depart": "08:01"},
        }
        assert_clear_refusal(self, *S.run_doc(d))

    def test_blocked_by_change_time(self):
        d = {
            "stops": ["A", "B", "C"],
            "routes": [
                {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
                {"id": "R2", "stops": ["B", "C"], "trips": [["08:11", "08:20"]]},
            ],
            "query": {"from": "A", "to": "C", "depart": "08:00"},
        }
        assert_clear_refusal(self, *S.run_doc(d))

    def test_unknown_destination_is_named(self):
        d = {
            "stops": ["A", "B"],
            "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
            "query": {"from": "A", "to": "Z", "depart": "08:00"},
        }
        code, out, err = S.run_doc(d)
        self.assertEqual(code, 1)
        self.assertIn("unknown stop Z", err)
        self.assertNotIn("Traceback", err)

    def test_random_refusals_agree_with_plain_search(self):
        rng = random.Random(3)
        for shape in S.SHAPES:
            for _ in range(12):
                model = S.gen_model(rng, shape, frequency_share=0.2)
                routes = S.expand(model)
                src, dst = rng.sample(model["stops"], 2)
                depart = rng.randrange(300, 1500)
                expected = S.oracle(routes, src, dst, depart, 3)
                code, out, err = S.run_doc(S.to_doc(rng, model, src, dst, depart))
                if expected is None:
                    assert_clear_refusal(self, code, out, err)
                else:
                    self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()
