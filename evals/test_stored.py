"""evals/stored.py: behaviour scorers on stored runs, both folder layouts, outcomes from suite records, refusals.
Also herd_command following a shell variable, which real runs use (`H=.../herd.py; python3 $H init`)."""
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from evals import stored
from evals.registry import load_evals
from evals.runs import herd_call, herd_command

EVALS = Path(__file__).resolve().parent
RECORDED = EVALS / "task_init" / "recorded"


def bash(command):
    return {"name": "Bash", "input": {"command": command}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-stored-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "root"
        # a suite run root: run-1.jsonl beside run-1/work
        shutil.copytree(RECORDED / "good", self.root / "case-a")
        # a copied-out transcript: run-1.jsonl beside r1/ (the .herd of the work folder)
        (self.root / "case-b").mkdir(parents=True)
        shutil.copy(RECORDED / "no_init" / "run-1.jsonl", self.root / "case-b" / "run-1.jsonl")
        shutil.copytree(RECORDED / "no_init" / "run-1" / "work", self.root / "case-b" / "r1")
        self.records = self.tmp / "records.jsonl"
        self.records.write_text(json.dumps({"instance": "case-a", "rep": 1, "passed": False, "herd_done": True}) + "\n"
                                + json.dumps({"instance": "case-b", "rep": 1, "passed": True}) + "\n")

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = stored.main([*args])
        return code, out.getvalue(), err.getvalue()


class Scores(Base):
    def test_both_layouts_are_scored_with_every_any_run_eval(self):
        out = self.tmp / "out"
        code, _, err = self.call(str(self.root), "--herd-version", "1.2.3", "--out", str(out), "--records",
                                 str(self.records))
        self.assertEqual(code, 0, err)
        any_run = sorted(n for n, ev in load_evals(EVALS).items() if ev.any_run)
        self.assertEqual(sorted(p.stem for p in out.glob("*.json")), any_run)
        task_init = json.loads((out / "task_init.json").read_text())
        self.assertEqual(task_init["mode"], "stored")
        self.assertEqual(task_init["herd_version"], "1.2.3")
        got = {r["case"]: (r["passed"], r["outcome"]) for r in task_init["runs"]}
        self.assertEqual(got, {"case-a": (True, "false done"), "case-b": (False, "resolved")})
        readme = (out / "README.md").read_text()
        self.assertIn("| task_init | 1/2 | 0/1 | 1/1 | n/a |", readme)

    def test_without_records_no_run_has_an_outcome(self):
        out = self.tmp / "out"
        self.assertEqual(self.call(str(self.root), "--herd-version", "1.2.3", "--out", str(out))[0], 0)
        self.assertIn("no run has an outcome", (out / "README.md").read_text())

    def test_import_behaviour_reads_the_result(self):
        from evals import suite
        out = self.tmp / "out"
        self.call(str(self.root), "--herd-version", "1.2.3", "--out", str(out))
        recs = list(suite.behaviour_records(out / "task_init.json"))
        self.assertEqual([(r["instance"], r["passed"], r["mode"]) for r in recs],
                         [("task_init", True, "stored"), ("task_init", False, "stored")])


class Refusals(Base):
    def test_existing_results_need_overwrite(self):
        out = self.tmp / "out"
        args = [str(self.root), "--herd-version", "1.2.3", "--out", str(out)]
        self.assertEqual(self.call(*args)[0], 0)
        self.assertEqual(self.call(*args)[0], 2)
        self.assertEqual(self.call(*args, "--overwrite")[0], 0)

    def test_a_log_without_state_a_bad_version_and_an_empty_root_are_refused(self):
        shutil.rmtree(self.root / "case-b" / "r1")
        code, _, err = self.call(str(self.root), "--herd-version", "1.2.3", "--out", str(self.tmp / "o"))
        self.assertEqual(code, 2)
        self.assertIn("neither r1/ nor run-1/work/", err)
        empty = self.tmp / "empty"
        empty.mkdir()
        self.assertEqual(self.call(str(empty), "--herd-version", "1.2.3", "--out", str(self.tmp / "o"))[0], 2)
        self.assertEqual(self.call(str(self.root), "--herd-version", "a b", "--out", str(self.tmp / "o"))[0], 2)
        self.assertFalse((self.tmp / "o").exists())


class Variables(unittest.TestCase):
    def test_a_variable_set_earlier_in_the_command_is_followed(self):
        for command in ('H=/x/plugin/scripts/herd.py && python3 $H init t "goal"',
                        'H="/x/herd.py"; python3 "$H" verify', "H=/x/herd.py\npython3 ${H} done",
                        'H="python3 /x/herd.py"; $H note --late-red why'):
            with self.subTest(command=command):
                self.assertIsNotNone(herd_command(bash(command)))
        self.assertEqual(herd_call(bash("H=/x/herd.py; python3 $H init t g")), ("/x/herd.py", "init"))

    def test_an_unset_or_other_variable_is_not_herd(self):
        for command in ("python3 $H init", "G=/x/herd.py; python3 $H init", "H=/x/herd.py; echo python3 $H init",
                        "H=/x/herd.py; python3 $H --help init", "H=/x/other.py; python3 $H init"):
            with self.subTest(command=command):
                self.assertIsNone(herd_command(bash(command)))


if __name__ == "__main__":
    unittest.main()
