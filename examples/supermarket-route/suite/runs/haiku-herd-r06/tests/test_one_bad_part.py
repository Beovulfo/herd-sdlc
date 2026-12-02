"""Attack: one-bad-part. An unreachable entry the request does not ask for is skipped
with a warning and cannot change the answer; a requested broken entry fails clearly."""
import os
import unittest

from tests import gen

# Row 1 is a wall, so row 2 is unreachable from S.
WALLED = "MAP\nS..\n###\n...\nPRODUCTS\n101:bread@0,2\n102:milk@2,0\n"


class OneBadPartTest(unittest.TestCase):
    def test_unrequested_unreachable_product_is_skipped_and_answer_unchanged(self):
        with_bad = gen.save(WALLED + "LIST\n101:bread\n")
        without_bad = gen.save("MAP\nS..\n###\n...\nPRODUCTS\n101:bread@0,2\nLIST\n101:bread\n")
        code1, out1, err1, _ = gen.run_cli(with_bad)
        code2, out2, err2, _ = gen.run_cli(without_bad)
        self.assertEqual(code1, 0, err1)
        self.assertEqual(code2, 0, err2)
        self.assertEqual(out1, out2)
        self.assertIn("warning:", err1)
        self.assertIn("102", err1)

    def test_requested_unreachable_product_fails(self):
        code, out, err, _ = gen.run_cli(gen.save(WALLED + "LIST\n102:milk\n"))
        self.assertEqual(code, 1)
        self.assertIn("milk", err)
        self.assertIn("cannot be reached", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(out, "")

    def test_fixture_with_requested_walled_in_product_fails(self):
        code, out, err, _ = gen.run_cli(os.path.join(gen.FIXTURES, "walled_in_requested.txt"))
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("error: "))
        self.assertNotIn("Traceback", err)

    def test_requested_off_map_entry_fails(self):
        code, out, err, _ = gen.run_cli(gen.save("MAP\nS..\nPRODUCTS\n101:bread@9,9\nLIST\n101:bread\n"))
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
