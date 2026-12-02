"""C5 and attack bad-input: every entry point gives one clear stderr line, exit 1, no traceback."""
import os
import tempfile
import unittest

from tests.helpers import run_cli, write

GOOD_MAP = "[map]\nS.....E\n[products]\n1:milk@0,5\n2:eggs@0,2\n[list]\n1:milk\n2:eggs\n"

BAD_MAPS = {
    "no map section": "[products]\n1:milk@0,5\n[list]\n1:milk\n",
    "no products section": "[map]\nS.E\n[list]\n1:milk\n",
    "unknown character": "[map]\nS.x.E\n[products]\n1:milk@0,2\n[list]\n1:milk\n",
    "no start": "[map]\n..E\n[products]\n1:milk@0,0\n[list]\n1:milk\n",
    "two starts": "[map]\nSS.E\n[products]\n1:milk@0,2\n[list]\n1:milk\n",
    "no exit": "[map]\nS..\n[products]\n1:milk@0,2\n[list]\n1:milk\n",
    "malformed product": "[map]\nS.E\n[products]\nmilk 0 2\n[list]\n1:milk\n",
    "product outside map": "[map]\nS.E\n[products]\n1:milk@5,5\n[list]\n1:milk\n",
    "unknown section": "[map]\nS.E\n[shelves]\n[products]\n1:milk@0,1\n[list]\n1:milk\n",
    "empty list": "[map]\nS.E\n[products]\n1:milk@0,1\n[list]\n",
    "empty map": "[map]\n[products]\n1:milk@0,0\n[list]\n1:milk\n",
    "unknown product id": "[map]\nS.E\n[products]\n1:milk@0,1\n[list]\n9:milk\n",
    "name differs from map": "[map]\nS.E\n[products]\n1:milk@0,1\n[list]\n1:bread\n",
    "no list section": "[map]\nS.E\n[products]\n1:milk@0,1\n",
}


class InputTests(unittest.TestCase):
    def assert_refused(self, proc):
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        lines = [line for line in proc.stderr.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1, proc.stderr)
        self.assertTrue(lines[0].startswith("error: "), lines[0])
        self.assertEqual(proc.stdout, "")

    def test_good_input_is_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "good.txt", GOOD_MAP)
            proc = run_cli("solve", path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refused(run_cli("solve", os.path.join(tmp, "nope.txt")))

    def test_unreadable_binary_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bin.txt")
            with open(path, "wb") as handle:
                handle.write(b"\xff\xfe\x00\x81")
            self.assert_refused(run_cli("solve", path))

    def test_directory_instead_of_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refused(run_cli("solve", tmp))

    def test_bad_map_and_list_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in BAD_MAPS.items():
                with self.subTest(case=name):
                    path = write(tmp, "case.txt", text)
                    self.assert_refused(run_cli("solve", path))

    def test_separate_list_file_missing_and_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            map_path = write(tmp, "map.txt", "[map]\nS.E\n[products]\n1:milk@0,1\n")
            self.assert_refused(run_cli("solve", map_path, "--list", os.path.join(tmp, "none.txt")))
            empty = write(tmp, "empty.txt", "   \n")
            self.assert_refused(run_cli("solve", map_path, "--list", empty))

    def test_bad_arguments_exit_one(self):
        proc = run_cli("solve")
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn("Traceback", proc.stderr)


if __name__ == "__main__":
    unittest.main()
