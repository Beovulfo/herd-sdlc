"""Attack: one bad part. An entry is skipped only when that cannot change a requested answer;
a broken requested entry fails clearly, and a warning with exit 0 is not a refusal."""
import unittest

from . import support as s


class OneBadPartTests(unittest.TestCase):

    def test_broken_requested_entry_fails(self):
        code, out, err = s.run_cli(
            "--map", s.fixture("bad", "unreachable.txt"),
            "--list", s.fixture("bad", "list_unreachable.txt"),
        )
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        self.assertIn("4:Tea", err)

    def test_unreachable_unrequested_entry_is_skipped_with_a_warning(self):
        code, out, err = s.run_cli(
            "--map", s.fixture("bad", "unreachable.txt"),
            "--list", s.fixture("hand", "list.txt"),
            "--summary",
        )
        self.assertEqual(code, 0, err)
        self.assertIn("warning:", err)
        self.assertIn("4:Tea", err)
        self.assertEqual(
            out.splitlines(),
            [
                "KPI route=optimized time_to_prepare=23 distance=8",
                "KPI route=baseline time_to_prepare=25 distance=10",
                "SAVING time=8.0%",
                "SAVING distance=20.0%",
            ],
        )

    def test_skipped_entry_does_not_change_the_answer(self):
        with_bad = s.run_cli(
            "--map", s.fixture("bad", "unreachable.txt"),
            "--list", s.fixture("bad", "list_ok.txt"),
            "--summary",
        )
        without = s.run_cli("--map", s.fixture("hand", "map.txt"), "--list", s.fixture("bad", "list_ok.txt"), "--summary")
        self.assertEqual(with_bad[0], 0, with_bad[2])
        self.assertEqual(with_bad[1], without[1])


if __name__ == "__main__":
    unittest.main()
