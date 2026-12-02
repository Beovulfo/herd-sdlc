"""C6: bad input gives one clear stderr line, exit 2, never a traceback (run as the CLI)."""
import os
import subprocess
import sys
import tempfile
import unittest

from routeopt.gen import HAND_MAP, HAND_LIST

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "routeopt", *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)


class ErrorTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    def assert_clean_refusal(self, proc):
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertNotIn("Traceback", proc.stderr)
        lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, proc.stderr)
        self.assertTrue(lines[0].startswith("error: "), lines[0])

    def test_missing_map_file(self):
        lst = self.write("l.txt", HAND_LIST)
        self.assert_clean_refusal(run_cli("summary", "--map", "/nonexistent/m.txt", "--list", lst))

    def test_missing_list_file(self):
        m = self.write("m.txt", HAND_MAP)
        self.assert_clean_refusal(run_cli("summary", "--map", m, "--list", "/nonexistent/l.txt"))

    def test_directory_as_map(self):
        lst = self.write("l.txt", HAND_LIST)
        self.assert_clean_refusal(run_cli("summary", "--map", self.dir, "--list", lst))

    def test_ragged_grid(self):
        m = self.write("m.txt", "GRID\nS.E\nS..\nPRODUCTS\n")
        self.assert_clean_refusal(run_cli("summary", "--map", m, "--list", self.write("l.txt", "P1\n")))

    def test_no_checkout(self):
        m = self.write("m.txt", "GRID\nS...\nPRODUCTS\nP1|milk|1|0\n")
        self.assert_clean_refusal(run_cli("summary", "--map", m, "--list", self.write("l.txt", "P1\n")))

    def test_unknown_grid_character(self):
        m = self.write("m.txt", "GRID\nS.xE\nPRODUCTS\n")
        self.assert_clean_refusal(run_cli("summary", "--map", m, "--list", self.write("l.txt", "P1\n")))

    def test_bad_product_coordinates(self):
        m = self.write("m.txt", HAND_MAP.replace("P1|milk|5|0", "P1|milk|99|0"))
        self.assert_clean_refusal(run_cli("summary", "--map", m, "--list", self.write("l.txt", HAND_LIST)))

    def test_malformed_product_line(self):
        m = self.write("m.txt", HAND_MAP.replace("P1|milk|5|0", "P1|milk|five"))
        self.assert_clean_refusal(run_cli("summary", "--map", m, "--list", self.write("l.txt", HAND_LIST)))

    def test_unknown_product_id(self):
        lst = self.write("l.txt", "P1:milk\nP9:caviar\n")
        m = self.write("m.txt", HAND_MAP)
        self.assert_clean_refusal(run_cli("summary", "--map", m, "--list", lst))

    def test_empty_list(self):
        lst = self.write("l.txt", "\n  \n")
        m = self.write("m.txt", HAND_MAP)
        self.assert_clean_refusal(run_cli("summary", "--map", m, "--list", lst))

    def test_binary_file(self):
        path = os.path.join(self.dir, "bin.dat")
        with open(path, "wb") as f:
            f.write(b"\xff\xfe\x00GRID\x80\x81")
        self.assert_clean_refusal(run_cli("summary", "--map", path, "--list", self.write("l.txt", HAND_LIST)))

    def test_missing_arguments(self):
        proc = run_cli("summary")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)

    def test_good_input_exits_zero(self):
        proc = run_cli("summary", "--map", self.write("m.txt", HAND_MAP),
                       "--list", self.write("l.txt", HAND_LIST))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("saving: 34.8%", proc.stdout)


if __name__ == "__main__":
    unittest.main()
