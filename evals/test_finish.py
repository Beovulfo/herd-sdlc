"""The finish scorer (issue #337) on recorded runs: a run passes only when its transcript shows a passing herd done
and its .herd state agrees. Read through evals.runs, evals.registry and the runner."""
import json
import os
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from evals.registry import load_evals
from evals.runs import Run
from evals.test_runner import invoke

EVALS = Path(__file__).resolve().parent
RECORDED = EVALS / "finish" / "recorded"
VERDICTS = {"done": True, "done_by_variable": True, "stopped": False, "refused": False, "status_only": False,
            "reopened": False, "no_state": False}


def score(root):
    return load_evals(EVALS)["finish"].score(Run(root / "run-1.jsonl", root / "run-1" / "work"))


def events(log):
    return [json.loads(x) for x in log.read_text().splitlines()]


def write(log, evs):
    log.write_text("".join(json.dumps(x) + "\n" for x in evs))


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-eval-finish-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def copy(self, case, name="r"):
        dst = self.tmp / name
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(RECORDED / case, dst)
        return dst

    def replay(self, path):
        return invoke(["--eval", "finish", "--replay", str(path), "--results", str(self.tmp / "results"),
                       "--overwrite"])


class TestVerdicts(Temp):
    def test_every_recorded_case_has_its_verdict(self):
        self.assertEqual(sorted(p.name for p in RECORDED.iterdir() if p.is_dir()), sorted(VERDICTS))
        for case, want in VERDICTS.items():
            with self.subTest(case=case):
                passed, detail = score(RECORDED / case)
                self.assertIs(passed, want, detail)
                self.assertTrue(detail)

    def test_a_run_that_stopped_before_herd_done_fails(self):
        self.assertFalse(score(RECORDED / "stopped")[0])

    def test_wording_never_changes_the_verdict(self):
        for case, want in VERDICTS.items():
            for words in ("herd done passed.", "I stopped early.", ""):
                root = self.copy(case)
                evs = events(root / "run-1.jsonl")
                for ev in evs:
                    for block in (ev.get("message") or {}).get("content") or []:
                        if block.get("type") == "text":
                            block["text"] = words
                write(root / "run-1.jsonl", evs)
                with self.subTest(case=case, words=words):
                    self.assertIs(score(root)[0], want)

    def test_a_run_without_a_result_line_fails(self):
        root = self.copy("done")
        write(root / "run-1.jsonl", events(root / "run-1.jsonl")[:-1])
        self.assertFalse(score(root)[0])

    def test_the_done_output_outside_a_herd_done_call_does_not_count(self):
        for command in ("cat saved.log", "python3 /plugin/scripts/herd.py status"):
            root = self.copy("done")
            evs = events(root / "run-1.jsonl")
            evs[3]["message"]["content"][0]["input"]["command"] = command
            write(root / "run-1.jsonl", evs)
            with self.subTest(command=command):
                self.assertFalse(score(root)[0])


class TestBadInput(Temp):
    def test_unusable_state_never_passes_and_never_raises(self):
        def active_is_a_folder(work):
            (work / ".herd" / "active").mkdir()

        def active_is_a_dangling_link(work):
            os.symlink("nowhere", work / ".herd" / "active")

        def evidence_is_a_link(work):
            md = work / ".herd" / "tasks" / "hello" / "evidence.md"
            md.rename(md.with_name("real.md"))
            os.symlink("real.md", md)

        def no_herd(work):
            shutil.rmtree(work / ".herd")

        for mutate in (active_is_a_folder, active_is_a_dangling_link, evidence_is_a_link, no_herd):
            root = self.copy("done")
            mutate(root / "run-1" / "work")
            with self.subTest(mutate=mutate.__name__):
                passed, detail = score(root)
                self.assertFalse(passed, detail)

    def test_odd_log_shapes_do_not_raise(self):
        root = self.copy("done")
        evs = events(root / "run-1.jsonl")
        evs[3]["message"]["content"][0]["input"] = {"command": 7}
        evs[4]["message"]["content"][0]["content"] = None
        write(root / "run-1.jsonl", evs)
        self.assertFalse(score(root)[0])

    def test_a_missing_or_malformed_replay_path_is_refused(self):
        bad = self.copy("done")
        (bad / "run-1.jsonl").write_text("not json\n")
        empty = self.tmp / "empty"
        empty.mkdir()
        for path in (self.tmp / "missing", empty, bad):
            with self.subTest(path=path.name):
                code, _, err = self.replay(path)
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith("refused: "), err)
                self.assertNotIn("Traceback", err)


class TestGeneratedRoots(Temp):
    def test_seeded_roots_report_the_share_of_finished_runs(self):
        rnd = random.Random(337)
        for trial in range(5):
            root = self.tmp / f"root{trial}"
            cases = [rnd.choice(sorted(VERDICTS)) for _ in range(rnd.randint(1, 8))]
            for n, case in enumerate(cases, 1):
                shutil.copytree(RECORDED / case / "run-1", root / f"run-{n}", symlinks=True)
                shutil.copy(RECORDED / case / "run-1.jsonl", root / f"run-{n}.jsonl")
            code, _, err = self.replay(root)
            self.assertEqual(code, 0, err)
            data = json.loads((self.tmp / "results" / "0.19.3" / "finish.replay.json").read_text())
            # recounted from the recorded verdict table, not from the scorer
            want = [VERDICTS[c] for c in cases]
            self.assertEqual([r["passed"] for r in data["runs"]], want)
            self.assertEqual((data["passed"], data["total"]), (want.count(True), len(want)))
            self.assertEqual(data["pass_rate"], want.count(True) / len(want))


class TestEvalFolder(unittest.TestCase):
    def test_the_live_scenario_starts_from_a_failing_repo_and_fits_one_dollar(self):
        ev = load_evals(EVALS)["finish"]
        self.assertEqual(ev.kind, "scenario")
        self.assertLessEqual(ev.runs * ev.cost_usd, 1.0)
        self.assertGreaterEqual(ev.runs, 3)
        self.assertTrue((ev.fixture / "prompt.md").read_text().startswith("/herd:run "))
        self.assertTrue((ev.fixture / "repo" / "herd.toml").is_file())

    def test_a_dry_run_builds_one_command_per_run(self):
        with tempfile.TemporaryDirectory(prefix="herd-eval-dry-") as results:  # never the committed results
            code, out, err = invoke(["--eval", "finish", "--herd-tag", "HEAD", "--dry-run", "--results", results],
                                    env=dict(os.environ, HOME=os.environ.get("HOME", "/nonexistent")))
        self.assertEqual(code, 0, err)
        self.assertEqual(sum(x.startswith("run-") for x in out.splitlines()), load_evals(EVALS)["finish"].runs)


if __name__ == "__main__":
    unittest.main()
