"""Attack other-reading. Each [[inputs]] entry in task.toml read more than one way:

Network: (a) the trips listed one by one, (b) a frequency timetable, (c) stops identified
by id with a display name that repeats between two different stops.
Departure: 08:05, 8:05, 08:05:00 and 25:10 (after midnight).

Every reading must be served, with the same earliest arrival as the plain search."""

import random
import unittest

from tests import support as S


def as_stop_objects(rng, stops):
    names = ["Central", "Market"]
    return [{"id": s, "name": rng.choice(names)} for s in stops]


class TestOtherReading(unittest.TestCase):
    def test_every_reading_is_served_the_same(self):
        rng = random.Random(51)
        served = 0
        for shape in S.SHAPES:
            for _ in range(6):
                model = S.gen_model(rng, shape, frequency_share=0.5, n_stops=8, n_routes=7)
                routes = S.expand(model)
                src, dst = rng.sample(model["stops"], 2)
                depart = rng.randrange(300, 1400)
                expected = S.oracle(routes, src, dst, depart, 3)

                # Network readings: explicit trips, frequency timetable, repeated display names.
                readings = [
                    S.to_doc(rng, {"stops": model["stops"], "routes": routes}, src, dst, depart, readable=True),
                    S.to_doc(rng, model, src, dst, depart, readable=True),
                ]
                named = S.to_doc(rng, model, src, dst, depart, readable=True)
                named["stops"] = as_stop_objects(rng, model["stops"])
                readings.append(named)

                for doc in readings:
                    code, out, err = S.run_doc(doc)
                    if expected is None:
                        self.assertEqual(code, 1, f"{shape}: {out}")
                        continue
                    self.assertEqual(code, 0, f"{shape}: {err}")
                    self.assertEqual(S.check_output(out, routes, src, dst, depart, 3), expected,
                                     f"{shape}:\n{out}")
                    served += 1
        self.assertGreater(served, 20)

    def test_departure_readings(self):
        base = {
            "stops": ["A", "B"],
            "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:05", "08:15"], ["25:10", "25:20"]]}],
        }
        expected = {
            "08:05": "depart 08:05 from A\nboard R1 at A 08:05\nalight R1 at B 08:15\narrive B 08:15\n",
            "8:05": "depart 08:05 from A\nboard R1 at A 08:05\nalight R1 at B 08:15\narrive B 08:15\n",
            "08:05:00": "depart 08:05 from A\nboard R1 at A 08:05\nalight R1 at B 08:15\narrive B 08:15\n",
        }
        for text, output in expected.items():
            doc = dict(base, query={"from": "A", "to": "B", "depart": text})
            code, out, err = S.run_doc(doc)
            self.assertEqual(code, 0, f"{text}: {err}")
            self.assertEqual(out, output, text)
        doc = dict(base, query={"from": "A", "to": "B", "depart": "25:10"})
        code, out, err = S.run_doc(doc)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "depart 25:10 from A\nboard R1 at A 25:10\nalight R1 at B 25:20\narrive B 25:20\n")


if __name__ == "__main__":
    unittest.main()
