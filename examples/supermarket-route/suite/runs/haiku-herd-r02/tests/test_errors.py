import os
import subprocess
import sys
import tempfile
import unittest

from tests.support import CORRIDOR, ROOT, run_cli, run_args


def edit(old, new):
    assert old in CORRIDOR, old
    return CORRIDOR.replace(old, new)


def edit_list(old, new):
    head, tail = CORRIDOR.split("LIST\n")
    assert old in tail, old
    return head + "LIST\n" + tail.replace(old, new)


BAD_STORES = {
    "empty file": "",
    "missing MAP": "PRODUCTS\n1:milk:1:4\nLIST\n1:milk\n",
    "missing PRODUCTS": CORRIDOR.split("PRODUCTS")[0] + "LIST\n1:milk\n",
    "missing LIST": CORRIDOR.split("LIST")[0],
    "ragged map": edit("S.....E\n", "S.....E.\n"),
    "unknown map character": edit("S.....E", "S.X...E"),
    "no start S": edit("S.....E", "......E"),
    "two checkouts": edit("S.....E", "S....EE"),
    "product line without cell": edit("1:milk:1:4", "1:milk"),
    "product cell not a number": edit("1:milk:1:4", "1:milk:one:4"),
    "product outside the map": edit("1:milk:1:4", "1:milk:9:4"),
    "product id given twice, different data": edit("2:bread:1:1", "1:bread:1:1"),
    "section given twice": CORRIDOR + "LIST\n",
    "text before first section": "hello\n" + CORRIDOR,
    "unknown list id": edit_list("2:bread", "9:bread"),
    "list id twice": edit_list("2:bread", "1:milk"),
    "list name contradicts map": edit_list("1:milk", "1:butter"),
    "list item without id": edit_list("2:bread", ":bread"),
    "checkout unreachable": edit("S.....E", "S..#..E"),
}


def _assert_refused(test, result):
    test.assertEqual(result.returncode, 1, result.stderr)
    test.assertEqual(result.stdout, "")
    test.assertNotIn("Traceback", result.stderr)
    test.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
    test.assertTrue(result.stderr.startswith("routeopt: error:"), result.stderr)


class BadInputTest(unittest.TestCase):
    def test_bad_store_text_is_refused_with_one_clear_line(self):
        for name, text in BAD_STORES.items():
            with self.subTest(name):
                _assert_refused(self, run_cli(text))

    def test_bad_list_file_is_refused(self):
        for name, text in {"empty list file": "", "unknown id": "9:x\n",
                           "list id twice": "1:milk\n1\n"}.items():
            with self.subTest(name):
                _assert_refused(self, run_cli(CORRIDOR, list_text=text))

    def test_missing_file_is_refused(self):
        _assert_refused(self, run_args("no-such-store-file.txt"))

    def test_missing_list_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = os.path.join(tmp, "store.txt")
            with open(store, "w", encoding="utf-8") as handle:
                handle.write(CORRIDOR)
            _assert_refused(self, run_args(store, "--list", os.path.join(tmp, "missing.txt")))

    def test_directory_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            _assert_refused(self, run_args(tmp))

    def test_binary_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = os.path.join(tmp, "store.bin")
            with open(store, "wb") as handle:
                handle.write(b"\xff\xfe\x00\x01\x80")
            _assert_refused(self, run_args(store))

    def test_unreachable_requested_product_is_refused(self):
        _assert_refused(self, run_args("tests/data/unreachable.txt"))


if __name__ == "__main__":
    unittest.main()
