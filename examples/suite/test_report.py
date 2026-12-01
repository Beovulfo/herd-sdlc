"""Tests for report.py, run as a program on hand-solved inputs. Expected numbers are literal.
Run from examples/suite: python3 -m unittest test_report
"""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "report.py"
HEADER = ("| Arm | Runs | Quality mean (of 48) | Quality sd | Quality 95% CI | Fully correct | "
          "Bad inputs handled | $ per run | Minutes per run |")
SEPARATOR = "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"
KNOWN_ROW = "| {} | 3 | 44.00 | 4.00 | [34.06, 53.94] | 1 of 3 | 12 of 18 | 0.200 ± 0.100 | 10.0 ± 2.0 |"


def make_run(run, quality, full=False, bad=0, bad_max=6, usd=1.0, minutes=1.0, qmax=48):
    return {"run": run, "quality": quality, "quality_max": qmax, "fully_correct": full,
            "bad_inputs": bad, "bad_inputs_max": bad_max, "usd": usd, "minutes": minutes}


def known_runs():
    return [make_run("r1", 40, False, 3, usd=0.1, minutes=8),
            make_run("r2", 44, False, 4, usd=0.2, minutes=10),
            make_run("r3", 48, True, 5, usd=0.3, minutes=12)]


def make_arm(task="route", arm="plain", runs=None):
    return {"task": task, "arm": arm, "model": "model-a", "herd": None, "claude_code": "2.0.0",
            "runs": known_runs() if runs is None else runs}


def block(task, arm_names, row=KNOWN_ROW):
    rows = [row.format(name) for name in arm_names]
    return "\n".join([f"## {task}", "", HEADER, SEPARATOR, *rows]) + "\n"


def run_report(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, encoding="utf-8", timeout=20)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.count = 0

    def file_with(self, content):
        self.count += 1
        path = self.dir / f"arm{self.count}.json"
        path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode("utf-8"))
        return str(path)

    def ok(self, *args):
        p = run_report(*args)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout

    def refused(self, *args):
        out = self.dir / "never.md"
        p = run_report(*args, "--out", str(out))
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertEqual(p.stdout, "")
        self.assertEqual(len(p.stderr.splitlines()), 1, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertFalse(out.exists(), "--out written despite a refusal")
        return p.stderr


class Statistics(Base):
    def test_known_sample(self):
        # Qualities 40, 44, 48: mean 44, sample sd 4, t(2) = 4.303, half width 4.303 * 4 / sqrt(3) = 9.94.
        path = self.file_with(make_arm(arm="plain"))
        self.assertEqual(self.ok(path), block("route", ["plain"]))

    def test_two_runs_use_t_for_one_degree_of_freedom(self):
        # Qualities 10, 20: mean 15, sd sqrt(50) = 7.07, half width 12.706 * 5 = 63.53. The interval is not clipped.
        runs = [make_run("r1", 10, usd=1, minutes=1), make_run("r2", 20, usd=1, minutes=1)]
        text = self.ok(self.file_with(make_arm(arm="two", runs=runs)))
        self.assertIn("| two | 2 | 15.00 | 7.07 | [-48.53, 78.53] | 0 of 2 | 0 of 12 | 1.000 ± 0.000 | 1.0 ± 0.0 |", text)

    def test_thirty_runs_use_t_for_29_degrees_of_freedom(self):
        # Qualities 0 to 29: mean 14.5, sample sd sqrt(77.5) = 8.80, half width 2.045 * 8.8034 / sqrt(30) = 3.29.
        runs = [make_run(f"r{i}", i, usd=1, minutes=1) for i in range(30)]
        text = self.ok(self.file_with(make_arm(arm="long", runs=runs)))
        self.assertIn("| long | 30 | 14.50 | 8.80 | [11.21, 17.79] | 0 of 30 | 0 of 180 | 1.000 ± 0.000 | 1.0 ± 0.0 |", text)

    def test_quality_max_fraction_in_header(self):
        runs = [make_run("r1", 0.25, qmax=0.5), make_run("r2", 0.5, qmax=0.5)]
        self.assertIn("(of 0.5)", self.ok(self.file_with(make_arm(runs=runs))))


class Grouping(Base):
    def test_tasks_and_arms_sorted_and_arms_escaped(self):
        files = [make_arm("b", "z"), make_arm("a", "m"), make_arm("a", "p|q"), make_arm("b", "a"), make_arm("a", "B")]
        paths = [self.file_with(arm) for arm in files]
        expected = (block("a", ["B", "m", "p\\|q"]) + "\n" + block("b", ["a", "z"]))
        self.assertEqual(self.ok(*paths), expected)
        self.assertEqual(self.ok(*reversed(paths)), expected)


class Refusals(Base):
    def good_text(self):
        return json.dumps(make_arm(arm="plain"))

    def edited(self, edit):
        data = copy.deepcopy(make_arm(arm="plain"))
        edit(data)
        return data

    def test_unreadable_files(self):
        gone = self.dir / "gone.json"
        folder = self.dir / "folder.json"
        folder.mkdir()
        for path, name in ((str(gone), "gone.json"), (str(folder), "folder.json")):
            with self.subTest(name):
                self.assertIn(name, self.refused(path))

    def test_bad_bytes_and_json(self):
        cases = {
            "empty.json": b"",
            "latin1.json": "{\"task\": \"café\"}".encode("latin-1"),
            "broken.json": b"{",
            "deep.json": b"[" * 100000,
            "list.json": b"[]",
            "trailing.json": self.good_text().encode("utf-8") + b" {}",
            "nan.json": self.good_text().replace('"quality": 40', '"quality": NaN').encode("utf-8"),
            "infinity.json": self.good_text().replace('"quality": 40', '"quality": Infinity').encode("utf-8"),
            "huge.json": self.good_text().replace('"quality": 40', '"quality": 1e400').encode("utf-8"),
            "repeated.json": self.good_text().replace('"task": "route"', '"task": "route", "task": "x"').encode("utf-8"),
        }
        for name, content in cases.items():
            with self.subTest(name):
                self.assertIn(name, self.refused(self.file_with_name(name, content)))

    def file_with_name(self, name, content):
        path = self.dir / name
        path.write_bytes(content)
        return str(path)

    def test_bad_fields_and_values(self):
        cases = {
            "no task": lambda d: d.pop("task"),
            "no herd": lambda d: d.pop("herd"),
            "empty arm": lambda d: d.update(arm=""),
            "line break in task": lambda d: d.update(task="a\nb"),
            "herd number": lambda d: d.update(herd=1),
            "one run": lambda d: d.update(runs=d["runs"][:1]),
            "31 runs": lambda d: d.update(runs=[make_run(f"x{i}", 1) for i in range(31)]),
            "no usd": lambda d: d["runs"][0].pop("usd"),
            "usd as text": lambda d: d["runs"][0].update(usd="1"),
            "negative quality": lambda d: d["runs"][1].update(quality=-1),
            "boolean quality": lambda d: d["runs"][1].update(quality=True),
            "quality over max": lambda d: d["runs"][1].update(quality=49),
            "bad inputs over max": lambda d: d["runs"][1].update(bad_inputs=7),
            "bad inputs as float": lambda d: d["runs"][1].update(bad_inputs=2.0),
            "fully correct as text": lambda d: d["runs"][1].update(fully_correct="true"),
            "repeated run id": lambda d: d["runs"][1].update(run="r1"),
            "quality max differs in task": lambda d: d["runs"][0].update(quality_max=47),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                self.assertIn(f"{name}.json".replace(" ", "_"), self.refused(self.file_with_name(
                    f"{name}.json".replace(" ", "_"), json.dumps(self.edited(edit)).encode("utf-8"))))

    def test_two_files_refuse_together(self):
        one = self.file_with(make_arm(arm="a"))
        self.refused(one, one)
        self.refused(one, self.file_with(make_arm(arm="a")))
        self.refused(self.file_with(make_arm(arm="x", runs=[make_run("r1", 1), make_run("r2", 2)])),
                     self.file_with(make_arm(arm="y", runs=[make_run("r1", 1, qmax=47), make_run("r2", 2, qmax=47)])))

    def test_one_bad_file_refuses_the_good_ones(self):
        good = self.file_with(make_arm(arm="a"))
        bad = self.file_with_name("broken.json", b"{")
        self.assertIn("broken.json", self.refused(good, bad))
        self.assertIn("broken.json", self.refused(bad, good))

    def test_no_arguments_and_unknown_option(self):
        for args in ((), ("--bogus", self.file_with(make_arm()))):
            with self.subTest(args=args):
                p = run_report(*args)
                self.assertEqual((p.returncode, p.stdout), (2, ""))
                self.assertNotIn("Traceback", p.stderr)

    def test_out_cannot_be_written(self):
        p = run_report(self.file_with(make_arm()), "--out", str(self.dir / "no" / "dir.md"))
        self.assertEqual((p.returncode, p.stdout, len(p.stderr.splitlines())), (2, "", 1), p.stderr)
        self.assertNotIn("Traceback", p.stderr)


class Out(Base):
    def test_out_writes_the_same_bytes_as_stdout(self):
        paths = [self.file_with(make_arm("été", "b")), self.file_with(make_arm("été", "a"))]
        text = self.ok(*paths)
        self.assertIn("±", text)
        out = self.dir / "report.md"
        out.write_text("old content\n", encoding="utf-8")
        self.assertEqual(self.ok(*paths, "--out", str(out)), "")
        self.assertEqual(out.read_bytes(), text.encode("utf-8"))


class Edges(Base):
    @unittest.skipUnless(importlib.util.find_spec("resource"), "needs POSIX file size limits")
    def test_failed_write_keeps_the_old_report(self):
        out = self.dir / "report.md"
        out.write_text("old report\n", encoding="utf-8")
        path = self.file_with(make_arm())
        limit = "import resource, runpy, sys; resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0)); " \
                "sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
        p = subprocess.run([sys.executable, "-c", limit, str(SCRIPT), path, "--out", str(out)],
                           capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual((p.returncode, len(p.stderr.splitlines())), (2, 1), p.stderr)
        self.assertEqual(out.read_text(encoding="utf-8"), "old report\n")
        self.assertEqual(sorted(x.name for x in self.dir.iterdir()), ["arm1.json", "report.md"])

    def test_large_integers_are_compared_exactly(self):
        big = 2 ** 53
        runs = [make_run("r1", big + 1, qmax=big), make_run("r2", big, qmax=big)]
        self.refused(self.file_with(make_arm(runs=runs)))

    def test_infinite_interval_is_refused(self):
        runs = [make_run("r1", 0, qmax=1e308), make_run("r2", 1e308, qmax=1e308)]
        self.refused(self.file_with(make_arm(runs=runs)))

    def test_backslash_before_pipe_stays_distinct(self):
        text = self.ok(self.file_with(make_arm(arm="a\\|b")))
        self.assertIn("| a\\\\\\|b |", text)


if __name__ == "__main__":
    unittest.main()
