import unittest

from busplanner import plan, parse_network

TEXT = """stop A
stop B
stop C
route R1
trip T1 A 08:00 B 08:10
route R2
trip T2 B 08:12 C 08:20
trip T3 B 08:13 C 08:30
"""


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.network = parse_network(TEXT)

    def test_two_minutes_is_too_short(self):
        # T2 leaves B at 08:12, only two minutes after T1 arrives, so it cannot be used.
        journey = plan(self.network, "A", "C", "08:00", 3)
        self.assertEqual([leg.trip for leg in journey.legs], ["T1", "T3"])

    def test_exactly_the_minimum_is_allowed(self):
        text = "stop A\nstop B\nstop C\nroute R\ntrip T1 A 08:00 B 08:10\nroute S\ntrip T2 B 08:13 C 08:20\n"
        journey = plan(parse_network(text), "A", "C", "08:00", 3)
        self.assertEqual(journey.arrive, 8 * 3600 + 20 * 60)
        self.assertEqual([leg.trip for leg in journey.legs], ["T1", "T2"])

    def test_one_second_short_is_not_allowed(self):
        text = "stop A\nstop B\nstop C\nroute R\ntrip T1 A 08:00 B 08:10:00\nroute S\ntrip T2 B 08:12:59 C 08:20\n"
        self.assertIsNone(plan(parse_network(text), "A", "C", "08:00", 3))

    def test_minimum_is_configurable(self):
        self.assertIsNone(plan(self.network, "A", "C", "08:00", 4))
        self.assertIsNotNone(plan(self.network, "A", "C", "08:00", 2))

    def test_zero_minimum_allows_any_gap(self):
        text = "stop A\nstop B\nstop C\nroute R\ntrip T1 A 08:00 B 08:10\nroute S\ntrip T2 B 08:10 C 08:20\n"
        journey = plan(parse_network(text), "A", "C", "08:00", 0)
        self.assertEqual(journey.arrive, 8 * 3600 + 20 * 60)

    def test_same_trip_has_no_penalty(self):
        text = "stop A\nstop B\nstop C\nroute R\ntrip T1 A 08:00 B 08:01 C 08:02\n"
        journey = plan(parse_network(text), "A", "C", "08:00", 3)
        self.assertEqual(len(journey.legs), 1)
        self.assertEqual(journey.arrive, 8 * 3600 + 120)

    def test_start_has_no_penalty(self):
        journey = plan(self.network, "A", "B", "08:00", 3)
        self.assertEqual(journey.arrive, 8 * 3600 + 600)


if __name__ == "__main__":
    unittest.main()
