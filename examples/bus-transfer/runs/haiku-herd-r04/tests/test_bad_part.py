import unittest

from tests.support import run_cli, write_temp


class BadPartTests(unittest.TestCase):
    def test_broken_part_that_the_answer_uses_fails_clearly(self):
        text = "stop A\nstop B\nroute R\ntrip T1 A 08:00 Z 08:10\n"
        result = run_cli([write_temp(text), "A", "B", "08:00"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown stop Z", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_broken_part_the_answer_does_not_use_still_refuses(self):
        # The broken trip cannot be skipped safely: it could be the one that changes the answer.
        text = (
            "stop A\nstop B\nstop C\nroute R\ntrip T1 A 08:00 B 08:10\n"
            "route S\ntrip T2 A 09:00 Z 09:10\n"
        )
        result = run_cli([write_temp(text), "A", "B", "08:00"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown stop Z", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_requested_stop_unreachable_by_name_is_refused(self):
        text = "stop A\nstop B\nroute R\ntrip T1 A 08:00 B 08:10\n"
        result = run_cli([write_temp(text), "A", "Nowhere", "08:00"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown stop 'Nowhere'", result.stderr)


if __name__ == "__main__":
    unittest.main()
