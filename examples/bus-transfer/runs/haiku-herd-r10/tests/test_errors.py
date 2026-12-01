"""C5 and bad-input attack: every entry point refuses bad input with one message, exit 1, no traceback."""
import os
import tempfile
import unittest

from tests import _gen as g

GOOD = """stop A a
stop B b
route R A B
trip T R 08:00 08:10
query A B 07:00
"""

CASES = {
    "empty file": "",
    "only comments": "# nothing\n",
    "unknown record": GOOD + "bus X\n",
    "stop without id": "stop\n" + GOOD,
    "route with one stop": GOOD.replace("route R A B", "route R A"),
    "route unknown stop": GOOD.replace("route R A B", "route R A Q"),
    "route defined twice": GOOD + "route R A B\n",
    "trip wrong count": GOOD.replace("08:00 08:10", "08:00"),
    "trip bad time": GOOD.replace("08:00 08:10", "8:0 08:10"),
    "trip minutes 60": GOOD.replace("08:00 08:10", "08:60 08:10"),
    "trip decreasing": GOOD.replace("08:00 08:10", "08:10 08:00"),
    "trip unknown route": GOOD.replace("trip T R", "trip T Q"),
    "trip id twice": GOOD + "trip T R 09:00 09:10\n",
    "conn wrong count": GOOD + "conn X A 09:00 B\n",
    "conn arrives before leaving": GOOD + "conn X A 09:10 B 09:00\n",
    "conn unknown stop": GOOD + "conn X A 09:00 Q 09:10\n",
    "conn does not chain": GOOD + "conn X A 09:00 B 09:10\nconn X A 09:20 B 09:30\n",
    "query missing": GOOD.replace("query A B 07:00\n", ""),
    "two queries": GOOD + "query A B 07:00\n",
    "query unknown stop": GOOD.replace("query A B", "query A Q"),
    "query bad time": GOOD.replace("07:00", "7-00"),
    "query wrong count": GOOD.replace("query A B 07:00", "query A B"),
}


class BadInput(unittest.TestCase):
    def test_feed_entries_refused(self):
        for name, text in CASES.items():
            path = g.write_tmp(text)
            res = g.run_cli(path)
            with self.subTest(name):
                self.assertEqual(res.returncode, 1, res.stderr)
                self.assertNotIn("Traceback", res.stderr)
                self.assertTrue(res.stderr.startswith("error: "), res.stderr)
                self.assertEqual(len(res.stderr.strip().splitlines()), 1, res.stderr)
                self.assertEqual(res.stdout, "")

    def test_file_entry_points(self):
        d = tempfile.mkdtemp(prefix="planner-test-")
        for path in (os.path.join(d, "missing.txt"), d):  # missing file and a directory
            res = g.run_cli(path)
            with self.subTest(path=os.path.basename(path)):
                self.assertEqual(res.returncode, 1)
                self.assertNotIn("Traceback", res.stderr)
                self.assertTrue(res.stderr.startswith("error: "))

    def test_binary_file_refused(self):
        d = tempfile.mkdtemp(prefix="planner-test-")
        path = os.path.join(d, "bin.txt")
        with open(path, "wb") as fh:
            fh.write(b"\xff\xfe\x00\x81 junk")
        res = g.run_cli(path)
        self.assertEqual(res.returncode, 1)
        self.assertNotIn("Traceback", res.stderr)

    def test_option_entry_points(self):
        path = g.write_tmp(GOOD)
        for args in (["--min-change", "-1"], ["--min-change", "abc"], ["--min-change"],
                     ["--bogus"], [path]):
            res = g.run_cli(path, *args)
            with self.subTest(args=args):
                self.assertEqual(res.returncode, 1, res.stderr)
                self.assertNotIn("Traceback", res.stderr)

    def test_missing_argument(self):
        import subprocess, sys
        res = subprocess.run([sys.executable, g.PLANNER], capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)
        self.assertNotIn("Traceback", res.stderr)


if __name__ == "__main__":
    unittest.main()
