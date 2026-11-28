"""Tests for the scripts that turn benchmark runs into the numbers in BENCHMARK.md.

Run from this folder: python3 -m unittest test_scoring
"""
import contextlib
import io
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent
REPO = EXAMPLE.parent.parent
sys.path.insert(0, str(HERE))
import aggregate  # noqa: E402
import robustness_probe as rp  # noqa: E402

PM = re.compile(r"^(-?[\d.]+) ± (-?[\d.]+)$")


def benchmark_rows():
    """The four 0.3.1 columns of the results table in BENCHMARK.md, row by row."""
    lines = (EXAMPLE / "BENCHMARK.md").read_text().splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("| Measure | Sonnet + Herd 0.3.1 |"))
    rows = []
    for ln in lines[start + 2:]:
        if not ln.startswith("|"):
            break
        cells = [c.strip().replace("**", "") for c in ln.strip("|").split("|")]
        rows.append((cells[0], cells[1:5]))
    return rows


def decimals(s):
    return len(s.split(".")[1]) if "." in s else 0


def same(printed, published):
    """True when printed equals published at the published precision."""
    a, b = PM.match(printed), PM.match(published)
    if not (a and b):
        return printed == published
    for x, y in zip(a.groups(), b.groups()):
        tol = 0.5 * 10 ** -decimals(x) + 0.5 * 10 ** -decimals(y) + 1e-9
        if abs(float(x) - float(y)) > tol:
            return False
    return True


class TestAggregate(unittest.TestCase):
    def test_main_prints_the_published_table(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            aggregate.main()
        printed = [[c.strip() for c in ln.strip("|").split("|")] for ln in out.getvalue().splitlines()[2:]]
        published = benchmark_rows()
        self.assertEqual(len(printed), len(published))
        for row, (measure, cells) in zip(printed, published):
            for got, want in zip(row[1:], cells):
                self.assertTrue(same(got, want), f"{measure}: aggregate.py prints {got}, BENCHMARK.md says {want}")

    def parse_text(self, text):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "results").mkdir()
            (Path(t) / "results" / "r.txt").write_text(text)
            with mock.patch.object(aggregate, "ROOT", Path(t)):
                return aggregate.parse("r")

    def test_parse_rejects_a_missing_probe_line(self):
        for text in ("", "| S | 16 | 16 of 16 | 16 of 16 | 30.0% | 9.0% | 10 of 16 | 0.1 | x |\n"):
            with self.assertRaisesRegex(ValueError, "probe row"):
                self.parse_text(text)

    def test_parse_rejects_missing_tier_rows(self):
        full = (EXAMPLE / "runs" / "results" / "haiku-herd-1.txt").read_text()
        truncated = "\n".join(ln for ln in full.splitlines() if not ln.startswith("| XL "))
        with self.assertRaisesRegex(ValueError, "tier XL"):
            self.parse_text(truncated)
        self.assertEqual(self.parse_text(full)[0], 6)


FAKES = {
    "ok": "print('route 1 2')",
    "clean error": "import sys; sys.exit('unknown product')",
    "CRASH": "raise RuntimeError('boom')",
    "HANG": "import time; time.sleep(5)",
    "silent": "pass",
    "FAILS": "import sys; sys.exit(3)",
}


class TestClassify(unittest.TestCase):
    def check(self, outcome, sc):
        with tempfile.TemporaryDirectory() as t:
            cli = Path(t) / "cli.py"
            cli.write_text(FAKES[outcome] + "\n")
            self.assertEqual(rp.classify(sc, [str(cli)], t, timeout=0.5), outcome)

    def test_ok(self):
        self.check("ok", "normal")

    def test_clean_error(self):
        self.check("clean error", "unknown_id")

    def test_crash(self):
        self.check("CRASH", "malformed_map")

    def test_hang(self):
        self.check("HANG", "normal")

    def test_silent(self):
        self.check("silent", "unreachable")

    def test_fails(self):
        self.check("FAILS", "normal")


class TestScripts(unittest.TestCase):
    def test_probe_runs_matches_the_stored_probe_row(self):
        h = "examples/supermarket-route"
        p = subprocess.run([sys.executable, f"{h}/verifier/probe_runs.py",
                            f"haiku-herd-1={h}/runs/haiku-herd-1:{h}/runs/adapters/haiku-herd-1.py"],
                           cwd=REPO, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        stored = (EXAMPLE / "runs" / "results" / "haiku-herd-1.txt").read_text().splitlines()[0]
        self.assertEqual(p.stdout.splitlines()[-1], stored)

    def test_score_run_refuses_a_run_without_adapter(self):
        for args in (["no-such-run"], []):
            p = subprocess.run(["sh", "examples/supermarket-route/verifier/score_run.sh", *args],
                               cwd=REPO, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(p.returncode, 0, p.stdout)
            self.assertIn("no adapter", p.stderr)


if __name__ == "__main__":
    unittest.main()
