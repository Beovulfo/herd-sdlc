"""C5: bad input gives one clear message on stderr and a non-zero exit, with no traceback."""
import os
import unittest

from tests import gen

GOOD_MAP = "MAP\nS..\n...\nPRODUCTS\n101:bread@0,2\nLIST\n101:bread\n"


class ErrorTest(unittest.TestCase):
    def assert_clean_refusal(self, args, label):
        code, out, err, _ = gen.run_cli(*args)
        self.assertEqual(code, 1, f"{label}: exit code, stderr={err!r}")
        self.assertTrue(err.startswith("error: "), f"{label}: stderr={err!r}")
        self.assertEqual(err.count("\n"), 1, f"{label}: one message only, stderr={err!r}")
        self.assertNotIn("Traceback", err, label)
        self.assertEqual(out, "", label)

    def test_missing_store_file(self):
        self.assert_clean_refusal([os.path.join(gen.ROOT, "no-such-file.txt")], "missing file")

    def test_missing_list_file(self):
        self.assert_clean_refusal([gen.save(GOOD_MAP.split("LIST")[0]), "--list", "no-such-list.txt"],
                                  "missing list file")

    def test_unreadable_bytes(self):
        path = os.path.join(gen._DIR, "binary.txt")
        with open(path, "wb") as handle:
            handle.write(b"MAP\n\xff\xfe\n")
        self.assert_clean_refusal([path], "not UTF-8")

    def test_malformed_map_row(self):
        self.assert_clean_refusal([gen.save("MAP\nS..\n..\nPRODUCTS\n101:bread@0,2\nLIST\n101:bread\n")],
                                  "short map row")

    def test_bad_map_character(self):
        self.assert_clean_refusal([gen.save("MAP\nS.x\n...\nPRODUCTS\n101:bread@0,2\nLIST\n101:bread\n")],
                                  "unknown map cell")

    def test_no_start_cell(self):
        self.assert_clean_refusal([gen.save("MAP\n...\n...\nPRODUCTS\n101:bread@0,2\nLIST\n101:bread\n")],
                                  "no S")

    def test_malformed_product_line(self):
        self.assert_clean_refusal([gen.save("MAP\nS..\nPRODUCTS\n101 bread 0,2\nLIST\n101\n")],
                                  "product line without : and @")

    def test_product_off_the_map(self):
        self.assert_clean_refusal([gen.save("MAP\nS..\nPRODUCTS\n101:bread@5,5\nLIST\n101:bread\n")],
                                  "off-map product")

    def test_unknown_product_in_list(self):
        self.assert_clean_refusal([gen.save("MAP\nS..\nPRODUCTS\n101:bread@0,2\nLIST\n999:ghost\n")],
                                  "unknown id")

    def test_unreachable_requested_product(self):
        self.assert_clean_refusal([os.path.join(gen.FIXTURES, "walled_in_requested.txt")], "unreachable")

    def test_empty_list(self):
        self.assert_clean_refusal([gen.save("MAP\nS..\nPRODUCTS\n101:bread@0,2\nLIST\n")], "empty list")

    def test_no_list_at_all(self):
        self.assert_clean_refusal([gen.save("MAP\nS..\nPRODUCTS\n101:bread@0,2\n")], "no list")

    def test_contradicting_product_ids(self):
        self.assert_clean_refusal([os.path.join(gen.FIXTURES, "dup_id.txt")], "same id, different data")


if __name__ == "__main__":
    unittest.main()
