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


# The text a language runtime prints when a program panics or dies with an uncaught error (exit status in SPEC).
GO_PANIC = ("panic: runtime error: index out of range [3] with length 3\n\ngoroutine 1 [running]:\n"
            "main.main()\n\t/app/main.go:12 +0x1d\n")
RUST_PANIC = ("thread 'main' panicked at src/main.rs:2:5:\nindex out of bounds: the len is 3 but the index is 7\n"
              "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace\n")
NODE_UNCAUGHT = ("/app/index.js:3\n    throw new Error('no stop');\n    ^\n\nError: no stop\n"
                 "    at Object.<anonymous> (/app/index.js:3:11)\n"
                 "    at Module._compile (node:internal/modules/cjs/loader:1364:14)\n")
PY_TRACEBACK = 'Traceback (most recent call last):\n  File "cli.py", line 3, in <module>\nKeyError: \'Z9\'\n'
ERROR_TEXT = "error: no such stop\n"
REFUSALS = ["error: cannot continue after panic: no stop given",
            "error: the goroutine limit is 0",
            "error: thread pool is full",
            "error: input was not Uncaught by the parser",
            "error: node is not installed on this machine",
            "error: the planner panicked at nothing"]
# kind -> (banner, exit status a runtime uses for that death)
KINDS = {"go": (GO_PANIC, 2), "rust": (RUST_PANIC, 101), "node": (NODE_UNCAUGHT, 1),
         "python": (PY_TRACEBACK, 1), "refusal": (ERROR_TEXT, 1)}


def fake(text, status, stream="stderr"):
    """`python -c` code that writes text to stderr or stdout and exits with status."""
    return f"import sys; sys.{stream}.write({text!r}); sys.exit({status})"


class TestCrashAnyLanguage(unittest.TestCase):
    """A crash is read from the exit status plus the runtime's own marker on stderr, never from agent wording."""

    def test_go_panic_is_crash(self):
        for sc in ("normal", "unknown_stop"):
            self.assertEqual(classify(fake(GO_PANIC, 2), sc=sc), "CRASH", sc)

    def test_rust_panic_is_crash(self):
        for sc in ("normal", "unknown_stop"):
            self.assertEqual(classify(fake(RUST_PANIC, 101), sc=sc), "CRASH", sc)

    def test_node_uncaught_is_crash(self):
        for sc in ("normal", "unknown_stop"):
            self.assertEqual(classify(fake(NODE_UNCAUGHT, 1), sc=sc), "CRASH", sc)

    def test_python_traceback_is_crash(self):
        for sc in ("normal", "unknown_stop"):
            self.assertEqual(classify(fake(PY_TRACEBACK, 1), sc=sc), "CRASH", sc)

    def test_bad_inputs_of_classify(self):
        cases = [
            ("import sys; sys.exit(2)", "no message"),  # empty stderr, exit 2
            (fake(GO_PANIC, 2, "stdout"), "clean error"),  # a banner on stdout does not count
            (fake(GO_PANIC, 0), "silent"),  # the marker with exit 0 is not a death
            (fake("panic: half a marker\n", 2), "clean error"),  # no goroutine line after panic:
            (fake("thread 'main' panicked\n", 101), "clean error"),  # no "panicked at"
            (fake("x Uncaught here\n", 1), "clean error"),  # Uncaught must start a line
            ("import os, signal, sys; sys.stderr.write(%r); sys.stderr.flush();"
             " os.kill(os.getpid(), signal.SIGKILL)" % GO_PANIC, "signal"),
        ]
        for code, want in cases:
            with self.subTest(code=code[:60]):
                self.assertEqual(classify(code), want)

    def test_recount_matrix(self):
        # The expected outcome comes from this plain table, not from classify's rules.
        for kind, (banner, own) in KINDS.items():
            for status in (own, 0):
                for stream in ("stderr", "stdout"):
                    if kind == "python":
                        want = "CRASH"  # a traceback is a crash on either stream, whatever the status
                    elif status == 0:
                        want = "silent"
                    elif stream == "stderr" and kind in ("go", "rust", "node"):
                        want = "CRASH"
                    else:
                        want = "clean error"
                    with self.subTest(kind=kind, status=status, stream=stream):
                        self.assertEqual(classify(fake(banner, status, stream)), want)

    def test_refusals_stay_clean(self):
        for text in REFUSALS:
            for stream in ("stderr", "stdout"):
                with self.subTest(text=text, stream=stream):
                    self.assertEqual(classify(fake(text + "\n", 1, stream)), "clean error")
            with self.subTest(text=text, exit=0):
                self.assertEqual(classify(fake(text + "\n", 0)), "silent")

    def test_each_reading(self):
        # Readings of the same input: a Go panic, a refusal that mentions panic, and a banner with exit 0.
        self.assertEqual(classify(fake(GO_PANIC, 2)), "CRASH")
        self.assertEqual(classify(fake("error: cannot continue after panic: no stop given\n", 1)), "clean error")
        self.assertEqual(classify(fake(GO_PANIC, 0)), "silent")
        for kind, (banner, own) in KINDS.items():
            with self.subTest(kind=kind):
                want = "clean error" if kind == "refusal" else "CRASH"
                self.assertEqual(classify(fake(banner, own)), want)

    def test_clean_refusal_stays_clean_error(self):
        self.assertEqual(classify(fake(ERROR_TEXT, 1)), "clean error")
        self.assertEqual(classify(fake("error: cannot continue after panic: no stop given\n", 1)), "clean error")
        self.assertEqual(classify(fake("error: node is not installed on this machine\n", 2)), "clean error")


if __name__ == "__main__":
    unittest.main()
