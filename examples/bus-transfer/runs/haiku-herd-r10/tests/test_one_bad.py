"""One-bad-part attack: a broken entry the answer needs is refused with a clear message.
The planner never skips a broken entry, so it never answers from a feed with one."""
import os
import unittest

from tests import _gen as g

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROKEN_REQ = os.path.join(ROOT, "tests", "fixtures", "broken_req.txt")
GOOD = """stop A a
stop B b
stop Z z
route R A B
trip T R 08:00 08:10
query A B 07:00
"""


class OneBad(unittest.TestCase):
    def test_broken_requested_conn_is_refused(self):
        res = g.run_cli(BROKEN_REQ)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("unknown stop 'Q'", res.stderr)

    def test_broken_unrelated_entry_is_refused_too(self):
        # the broken trip does not change this answer, but it is still refused: nothing is skipped
        text = GOOD + "trip U R 09:00 08:30\n"
        res = g.run_cli(g.write_tmp(text))
        self.assertEqual(res.returncode, 1)
        self.assertEqual(res.stdout, "")

    def test_unreachable_stop_in_unrelated_route_is_refused(self):
        text = GOOD + "route Q Z Q\n"
        res = g.run_cli(g.write_tmp(text))
        self.assertEqual(res.returncode, 1)

    def test_refusal_never_comes_with_exit_zero(self):
        for text in (GOOD + "conn X A 09:00 Q 09:10\n", GOOD + "bogus line\n"):
            res = g.run_cli(g.write_tmp(text))
            self.assertEqual(res.returncode, 1)
            self.assertEqual(res.stdout, "")


if __name__ == "__main__":
    unittest.main()
