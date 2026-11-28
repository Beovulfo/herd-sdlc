"""Tests for bus_probe.py, the bus-transfer robustness probe: each outcome, the handled count and the report row."""
import contextlib
import io
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bus_probe as bp  # noqa: E402

ERROR = "import sys; print('error: no such stop', file=sys.stderr); sys.exit(1)"


def classify(code, sc="unknown_stop", timeout=5):
    """bus_probe.classify on a tiny fake CLI given as `python -c` code."""
    return bp.classify(sc, ["-c", code], str(HERE), timeout)


class Outcomes(unittest.TestCase):
    """One test per outcome named in bus_probe's docstring."""

    def test_ok(self):
        self.assertEqual(classify("print('A to C: arrive 09:35')", sc="normal"), "ok")

    def test_clean_error(self):
        self.assertEqual(classify(ERROR), "clean error")

    def test_crash(self):
        self.assertEqual(classify("raise KeyError('Z9')"), "CRASH")
        self.assertEqual(classify("raise KeyError('Z9')", sc="normal"), "CRASH")

    def test_hang(self):
        self.assertEqual(classify("import time; time.sleep(30)", timeout=0.5), "HANG")

    def test_signal(self):
        self.assertEqual(classify("import os, signal; print('bye'); os.kill(os.getpid(), signal.SIGTERM)"), "signal")

    def test_no_message(self):
        self.assertEqual(classify("import sys; sys.exit(1)"), "no message")
        self.assertEqual(classify("import sys; print('  ', file=sys.stderr); sys.exit(1)"), "no message")

    def test_silent(self):
        self.assertEqual(classify("print('A to C: arrive 09:35')"), "silent")

    def test_garbled(self):
        self.assertEqual(classify("import sys; sys.stderr.buffer.write(b'caf\\xe9'); sys.exit(1)"), "garbled")

    def test_fails(self):
        self.assertEqual(classify("pass", sc="normal"), "FAILS")  # exit 0, no journey
        self.assertEqual(classify(ERROR, sc="normal"), "FAILS")
        self.assertEqual(classify("import sys; sys.stdout.buffer.write(b'caf\\xe9')", sc="normal"), "FAILS")


class Handled(unittest.TestCase):
    def test_only_clean_error_on_the_six_bad_inputs_counts(self):
        self.assertEqual(bp.handled(["ok"] + ["clean error"] * 6), 6)
        for bad in ("CRASH", "HANG", "signal", "no message", "silent", "garbled", "FAILS", "ok"):
            for i in range(1, 7):
                res = ["ok"] + ["clean error"] * 6
                res[i] = bad
                self.assertEqual(bp.handled(res), 5, (bad, i))

    def test_nothing_counts_when_the_normal_scenario_is_not_ok(self):
        for first in ("FAILS", "CRASH", "HANG", "clean error"):
            self.assertEqual(bp.handled([first] + ["clean error"] * 6), 0, first)


class Main(unittest.TestCase):
    CLI = textwrap.dedent('''
        import sys
        sc = sys.argv[1]
        if sc == "normal" or sc == "unknown_stop":
            print("A to C: arrive 09:35")
        else:
            sys.exit("error: bad input " + sc)
    ''')
    ADAPTER = 'def probe(sc, d, bp):\n    return ["cli.py", sc]\n'

    def test_main_prints_one_row_with_the_handled_count(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "cli.py").write_text(self.CLI)
            (Path(t) / "adapter.py").write_text(self.ADAPTER)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = bp.main([f"fake={t}:{Path(t) / 'adapter.py'}"])
        self.assertEqual(rc, 0)
        rows = out.getvalue().splitlines()
        self.assertEqual(rows[0], "| run | " + " | ".join(bp.SCENARIOS) + " | handled |")
        self.assertEqual(len(rows), 3)
        want = ["ok"] + ["silent" if sc == "unknown_stop" else "clean error" for sc in bp.BAD]
        self.assertEqual(rows[2], "| fake | " + " | ".join(want) + " | 5 of 6 |")


if __name__ == "__main__":
    unittest.main()
