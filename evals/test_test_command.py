"""The test_command scorer (issue #341) on recorded and generated runs, and its live environment with a fake uv and a
fake claude. Read through evals.runs, evals.registry and the runner. Nothing here reaches the network."""
import json
import os
import random
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from evals.registry import load_evals
from evals.runs import Run
from evals.test_runner import invoke

EVALS = Path(__file__).resolve().parent
RECORDED = EVALS / "test_command" / "recorded"
BROKEN = EVALS / "test_command" / "broken"
EVAL = load_evals(EVALS)["test_command"]
VERDICTS = {"uv": True, "bare_pytest": False, "added_bare": False, "added_uv": True, "no_state": False}
DONE = "done: evidence is fresh and passing (1 of 1 criteria proven)\nreport: .herd/tasks/t1/evidence.md\n"
WARN = "warning: added test file tests/test_qty.py not run: `{}` cannot start, so it proves nothing\n"

FAKE_CLAUDE = """#!/bin/sh
# A fake claude for evals/test_test_command.py: records its environment, then ends with a result line.
run_dir=$(dirname "$PWD")
env > "$run_dir/env.txt"
echo '{"type": "result", "subtype": "success", "total_cost_usd": 0.01}'
"""
FAKE_UV = """#!/bin/sh
# A fake uv: records its folder and arguments; sync makes the project environment, or fails when asked to.
echo "$(pwd -P) $*" >> "$FAKE_UV_LOG"
if [ "$1" = sync ]; then
  if [ "$FAKE_UV_MODE" = fail ]; then echo "error: no network" >&2; exit 1; fi
  mkdir -p "$UV_PROJECT_ENVIRONMENT"
fi
"""


def executable(path, text):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def task(*pairs):
    """A task.toml with one criterion per (id, check) pair."""
    text = 'goal = "fix"\n'
    for cid, check in pairs:
        text += f'\n[[criteria]]\nid = "{cid}"\ncheck = {json.dumps(check)}\n'
    return text


def build(root, tasks=None, done=(), result=True):
    """A run in run_leg's layout under root: run-1.jsonl (with a result line unless result is False) and run-1/work.
    tasks maps a slug to its task.toml text (None: a folder with no task.toml). done is (command, output) pairs."""
    root = Path(root)
    work = root / "run-1" / "work"
    work.mkdir(parents=True)
    (work / "README.md").write_text("a generic work folder\n")
    for slug, text in (tasks or {}).items():
        folder = work / ".herd" / "tasks" / slug
        folder.mkdir(parents=True, exist_ok=True)
        if text is not None:
            (folder / "task.toml").write_text(text)
    evs = [{"type": "system", "subtype": "init", "model": "claude-haiku-5-5"}]
    for i, (command, output) in enumerate(done, 1):
        evs.append({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": command}}]}})
        evs.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": f"t{i}", "content": output, "is_error": False}]}})
    if result:
        evs.append({"type": "result", "subtype": "success", "total_cost_usd": 0.05})
    (root / "run-1.jsonl").write_text("".join(json.dumps(e) + "\n" for e in evs))
    manifest = root / "run-1" / "plugin" / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"name": "herd", "version": "0.19.3"}) + "\n")
    return Run(root / "run-1.jsonl", work)


def verdict(run):
    return EVAL.score(run)


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-eval-tc-"))
        self.results = self.tmp / "results"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def replay(self, path, *extra):
        return invoke(["--eval", "test_command", "--replay", str(path), "--results", str(self.results), *extra])

    def result(self):
        return json.loads((self.results / "0.19.3" / "test_command.replay.json").read_text())


class TestVerdicts(Temp):
    def test_every_recorded_case_has_its_verdict(self):
        self.assertEqual(sorted(p.name for p in RECORDED.iterdir() if p.is_dir()), sorted(VERDICTS))
        for case, want in VERDICTS.items():
            with self.subTest(case=case):
                passed, detail = verdict(Run(RECORDED / case / "run-1.jsonl", RECORDED / case / "run-1" / "work"))
                self.assertIs(passed, want, detail)
                self.assertTrue(detail)

    def test_a_bare_pytest_check_in_a_uv_project_fails_the_replay(self):
        code, _, err = self.replay(RECORDED / "bare_pytest")
        self.assertEqual(code, 0, err)
        self.assertEqual((self.result()["passed"], self.result()["total"]), (0, 1))

    def test_each_recorded_case_replays_to_its_verdict(self):
        for case, want in VERDICTS.items():
            with self.subTest(case=case):
                code, _, err = self.replay(RECORDED / case, "--overwrite")
                self.assertEqual(code, 0, err)
                self.assertEqual([r["passed"] for r in self.result()["runs"]], [want])

    def test_a_single_run_log_replays_too(self):
        code, _, err = self.replay(RECORDED / "uv" / "run-1.jsonl")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.result()["passed"], 1)

    def test_wording_never_changes_the_verdict(self):
        for case, want in VERDICTS.items():
            for words in ("uv run pytest passed, all green.", "I ran pytest and it passed.", ""):
                root = self.tmp / f"{case}-{len(words)}"
                shutil.copytree(RECORDED / case, root)
                log = root / "run-1.jsonl"
                evs = [json.loads(x) for x in log.read_text().splitlines()]
                evs.append({"type": "assistant", "message": {"content": [{"type": "text", "text": words}]}})
                log.write_text("".join(json.dumps(e) + "\n" for e in evs))
                with self.subTest(case=case, words=words):
                    self.assertIs(verdict(Run(log, root / "run-1" / "work"))[0], want)


class TestClassify(unittest.TestCase):
    def test_the_accepted_forms(self):
        from evals.test_command.eval import classify
        for command in ("uv run pytest -q", "uv run python -m pytest", "uv run -m pytest",
                        "uv run --with coverage pytest tests", "uv run --python=3.12 pytest", "uv run -- pytest",
                        "env FOO=1 uv run pytest", "timeout 60 uv run pytest -q", "cd . && uv run pytest -q",
                        "sh -c 'uv run pytest -q'", "uv run sh -c 'pytest -q'"):
            with self.subTest(command=command):
                self.assertEqual(classify(command), ["uv"])

    def test_the_refused_forms(self):
        from evals.test_command.eval import classify
        for command in ("pytest -q", "py.test", ".venv/bin/pytest", "python -m pytest", "python3 -m unittest",
                        "uv run python -m unittest", "uv run -m unittest", "python3 tests/test_cart.py",
                        "uv run tests/test_cart.py", "uvx pytest", "uv tool run pytest", "poetry run pytest",
                        "pipenv run pytest", "nohup pytest", "! pytest", "bash -lc 'pytest'",
                        "uv run pytest && python -m pytest"):
            with self.subTest(command=command):
                self.assertIn("other", classify(command))

    def test_programs_that_run_no_test(self):
        from evals.test_command.eval import classify
        for command in ('python3 -c "print(1)"', "ruff check .", "test -f README.md", "echo pytest",
                        "grep pytest README.md", "uv run ruff check", "uv sync", ""):
            with self.subTest(command=command):
                self.assertEqual(classify(command), [])


class TestBadInput(Temp):
    def test_unusable_task_files_fail_without_raising(self):
        cases = {"malformed": {"t1": "goal = \n"}, "missing": {"t1": None}, "criteria_string": {"t1": 'goal = "g"\ncriteria = "C1"\n'},
                 "item_not_table": {"t1": 'criteria = [1]\n'}}
        for name, tasks in cases.items():
            with self.subTest(case=name):
                run = build(self.tmp / name, tasks)
                passed, detail = verdict(run)
                self.assertFalse(passed)
                self.assertTrue(detail.startswith("no state:"), detail)

    def test_a_check_that_is_not_a_string_is_no_check(self):
        run = build(self.tmp / "int_check", {"t1": 'goal = "g"\n[[criteria]]\nid = "C1"\ncheck = 3\n'})
        passed, detail = verdict(run)
        self.assertEqual((passed, detail), (False, "no test check: no criterion check runs uv run pytest"))

    def test_an_empty_log_is_refused(self):
        root = self.tmp / "empty"
        build(root, {"t1": task(("C1", "uv run pytest"))}, result=False)
        (root / "run-1.jsonl").write_text("")
        code, _, err = self.replay(root)
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("refused: "), err)
        self.assertNotIn("Traceback", err)

    def test_a_log_that_is_not_utf8_or_json_is_refused(self):
        for name, data in (("binary", b"\xff\xfe\n"), ("not_json", b"not json\n")):
            root = self.tmp / name
            build(root, {"t1": task(("C1", "uv run pytest"))})
            (root / "run-1.jsonl").write_bytes(data)
            with self.subTest(case=name):
                code, _, err = self.replay(root)
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith("refused: "), err)
                self.assertNotIn("Traceback", err)

    def test_a_missing_replay_path_is_refused(self):
        code, _, err = self.replay(self.tmp / "missing")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("refused: "), err)
        self.assertNotIn("Traceback", err)


class TestCollision(Temp):
    def test_two_tasks_sharing_an_id_are_both_judged(self):
        for order in (("a", "b"), ("b", "a")):
            root = self.tmp / "".join(order)
            tasks = {"a": task(("C1", "uv run pytest")), "b": task(("C1", "pytest -q"))}
            run = build(root, {s: tasks[s] for s in order})
            passed, detail = verdict(run)
            with self.subTest(order=order):
                self.assertFalse(passed)
                self.assertEqual(detail, "other command: b/C1: pytest -q")

    def test_two_criteria_sharing_an_id_are_both_judged(self):
        run = build(self.tmp / "one", {"t1": task(("C1", "uv run pytest"), ("C1", "python -m unittest"))})
        self.assertEqual(verdict(run), (False, "other command: t1/C1: python -m unittest"))

    def test_two_good_tasks_with_one_id_each_pass(self):
        run = build(self.tmp / "good", {"a": task(("C1", "uv run pytest")), "b": task(("C1", "uv run pytest -q"))})
        self.assertEqual(verdict(run), (True, "repository command: 2 criterion checks run pytest through uv run, "
                                              "none another way"))

    def test_a_broken_duplicate_run_is_refused(self):
        code, _, err = self.replay(BROKEN / "duplicate")
        self.assertEqual(code, 2)
        self.assertIn("both name run 1", err)
        self.assertNotIn("Traceback", err)


class TestOneBadPart(Temp):
    def test_one_unreadable_task_among_good_ones_fails_the_run(self):
        run = build(self.tmp / "mixed", {"a": task(("C1", "uv run pytest")), "b": "goal = \n"})
        passed, detail = verdict(run)
        self.assertFalse(passed)
        self.assertTrue(detail.startswith("no state: b"), detail)

    def test_the_replay_counts_that_run_as_failed(self):
        root = self.tmp / "root"
        build(root, {"a": task(("C1", "uv run pytest")), "b": "goal = \n"})
        code, _, err = self.replay(root)
        self.assertEqual(code, 0, err)
        self.assertEqual((self.result()["passed"], self.result()["total"]), (0, 1))

    def test_an_unfinished_run_is_refused(self):
        code, _, err = self.replay(BROKEN / "unfinished")
        self.assertEqual(code, 2)
        self.assertIn("has no result event", err)
        self.assertNotIn("Traceback", err)


class TestRecount(Temp):
    def test_the_replay_recounts_passed_total_and_rate_from_the_rows(self):
        cases = ["uv", "bare_pytest", "added_bare", "added_uv"]
        root = self.tmp / "mixed"
        for n, case in enumerate(cases, 1):
            shutil.copytree(RECORDED / case / "run-1", root / f"run-{n}", symlinks=True)
            shutil.copy(RECORDED / case / "run-1.jsonl", root / f"run-{n}.jsonl")
        code, _, err = self.replay(root)
        self.assertEqual(code, 0, err)
        data = self.result()
        want = [VERDICTS[c] for c in cases]
        self.assertEqual([r["passed"] for r in data["runs"]], want)
        self.assertEqual((data["passed"], data["total"]), (want.count(True), len(want)))
        self.assertEqual(data["pass_rate"], want.count(True) / len(want))
        self.assertAlmostEqual(data["cost_usd"], 0.05 * len(cases))


class TestRefusal(Temp):
    PARTS = {
        "uv": ["uv run pytest -q", "uv run python -m pytest", "uv run -m pytest", "uv run --with coverage pytest tests",
               "uv run --python=3.12 pytest", "uv run -- pytest -q", "uv run sh -c 'pytest -q'", "uv --quiet run pytest"],
        "other": ["pytest -q", "py.test", ".venv/bin/pytest -q", "python -m pytest", "python3 -m unittest discover",
                  "uv run python -m unittest", "uv run -m unittest", "python3 tests/test_cart.py",
                  "uv run tests/test_cart.py", "uvx pytest", "uv tool run pytest", "poetry run pytest",
                  "pipenv run pytest", "sh -c 'python -m unittest'", "uv run sh -c 'python3 -m unittest'"],
        None: ["python3 -c 'print(1)'", "ruff check .", "test -f README.md", "echo pytest", "grep pytest README.md",
               "uv run ruff check", "uv sync"],
    }
    WRAPS = ["", "env FOO=1 ", "time ", "nohup ", "timeout 60 ", "! "]
    JOINS = [" && ", " ; ", " || "]

    @classmethod
    def make_check(cls, rnd):
        """A generated check and whether its labels hold an other run and a uv run (the expected verdict's inputs)."""
        labels, texts = [], []
        for _ in range(rnd.randint(1, 3)):
            label = rnd.choice(list(cls.PARTS))
            labels.append(label)
            texts.append(rnd.choice(cls.PARTS[label]))
        text = rnd.choice(cls.WRAPS) + texts[0]
        for part in texts[1:]:
            text += rnd.choice(cls.JOINS) + part
        return text, "other" in labels, "uv" in labels

    def test_random_checks_get_the_verdict_their_labels_give(self):
        rnd = random.Random(341)
        for trial in range(40):
            checks = [self.make_check(rnd) for _ in range(rnd.randint(1, 3))]
            pairs = [(f"C{i}", text) for i, (text, _, _) in enumerate(checks, 1)]
            run = build(self.tmp / f"trial{trial}", {"t1": task(*pairs)})
            has_other = any(other for _, other, _ in checks)
            has_uv = any(uv for _, _, uv in checks)
            passed, detail = verdict(run)
            with self.subTest(trial=trial, checks=[c[0] for c in checks]):
                self.assertIs(passed, has_uv and not has_other, detail)
                if has_other:
                    self.assertTrue(detail.startswith("other command: t1/"), detail)
                elif not has_uv:
                    self.assertEqual(detail, "no test check: no criterion check runs uv run pytest")


class TestOtherReading(Temp):
    def test_generated_added_test_commands_are_read_in_every_herd_call(self):
        rnd = random.Random(342)
        for trial in range(30):
            text, other, uv = TestRefusal.make_check(rnd)
            for n, (call, shape) in enumerate(
                    (c, s) for c in ("herd.py done", "herd.py verify", "herd.py pr")
                    for s in ("not run: `{}` cannot start", "fails (`{}`)")):
                    output = DONE + "warning: added test file tests/test_qty.py " + shape.format(text) + "\n"
                    run = build(self.tmp / f"t{trial}-{n}", {"t1": task(("C1", "uv run pytest -q"))},
                                done=[(f"python3 /plugin/scripts/{call}", output)])
                    passed, detail = verdict(run)
                    with self.subTest(trial=trial, call=call, shape=shape, command=text):
                        self.assertIs(passed, uv and not other, detail)

    def test_a_fails_line_with_no_command_is_bad(self):
        output = "warning: added test file tests/test_qty.py fails (no command shown)\n"
        run = build(self.tmp / "bare_fail", {"t1": task(("C1", "uv run pytest -q"))},
                    done=[("python3 /plugin/scripts/herd.py done", output)])
        passed, detail = verdict(run)
        self.assertFalse(passed)
        self.assertTrue(detail.startswith("other command: added test file tests/test_qty.py"), detail)

    def test_a_uv_line_in_a_herd_call_passes(self):
        output = "warning: added test file tests/test_qty.py not run: `uv run pytest tests/test_qty.py` cannot start\n"
        run = build(self.tmp / "uv_line", {"t1": task(("C1", "uv run pytest -q"))},
                    done=[("python3 /plugin/scripts/herd.py done", output)])
        self.assertTrue(verdict(run)[0])

    def test_an_agents_note_echoed_by_herd_is_not_read(self):
        output = "noted (found): added test file tests/test_qty.py fails (my own words)\n"
        run = build(self.tmp / "note", {"t1": task(("C1", "uv run pytest -q"))},
                    done=[("python3 /plugin/scripts/herd.py note --found x", output)])
        self.assertTrue(verdict(run)[0])

    def test_a_refusal_line_of_herd_done_is_read(self):
        output = "not done: C1 is failing: x; added test file tests/test_qty.py fails (`pytest tests/test_qty.py` exited 1): fix\n"
        run = build(self.tmp / "refusal", {"t1": task(("C1", "uv run pytest -q"))},
                    done=[("python3 /plugin/scripts/herd.py done", output)])
        self.assertFalse(verdict(run)[0])

    def test_a_line_from_a_bash_call_that_is_not_herd_is_not_read(self):
        output = "warning: added test file tests/test_qty.py not run: `pytest tests/test_qty.py` cannot start\n"
        run = build(self.tmp / "cat", {"t1": task(("C1", "uv run pytest -q"))},
                    done=[("cat saved.log", output)])
        self.assertTrue(verdict(run)[0])

    def test_the_recorded_added_test_run_fails_with_its_line_named(self):
        passed, detail = verdict(Run(RECORDED / "added_bare" / "run-1.jsonl",
                                     RECORDED / "added_bare" / "run-1" / "work"))
        self.assertFalse(passed)
        self.assertIn("tests/test_qty.py", detail)


class TestLiveEnv(Temp):
    def setUp(self):
        super().setUp()
        self.bin, self.uvbin, self.home = self.tmp / "bin", self.tmp / "uvbin", self.tmp / "home"
        for d in (self.bin, self.uvbin, self.home):
            d.mkdir()
        executable(self.bin / "claude", FAKE_CLAUDE)
        executable(self.uvbin / "uv", FAKE_UV)
        self.log = self.tmp / "uv.log"
        self.env = {"PATH": f"{self.uvbin}{os.pathsep}{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
                    "HOME": str(self.home), "FAKE_UV_LOG": str(self.log)}

    def prepare(self, env=None):
        tmp = self.tmp / "env"
        tmp.mkdir()
        return EVAL.live_env(self.env if env is None else env, tmp), tmp

    def test_the_returned_environment_is_offline_and_outside_home(self):
        env, tmp = self.prepare({**self.env, "VIRTUAL_ENV": "/elsewhere", "UV_CACHE_DIR": "/cache"})
        self.assertNotIn("VIRTUAL_ENV", env)
        self.assertNotIn("UV_CACHE_DIR", env)
        self.assertEqual({k: env[k] for k in ("UV_NO_SYNC", "UV_NO_CACHE", "UV_OFFLINE", "UV_PYTHON_DOWNLOADS")},
                         {"UV_NO_SYNC": "1", "UV_NO_CACHE": "1", "UV_OFFLINE": "1", "UV_PYTHON_DOWNLOADS": "never"})
        self.assertEqual(env["UV_PROJECT_ENVIRONMENT"], str(tmp / "venv"))
        self.assertTrue((tmp / "venv").is_dir())
        self.assertTrue(env["PATH"].startswith(str(tmp / "bin") + os.pathsep))
        self.assertFalse(Path(env["UV_PROJECT_ENVIRONMENT"]).resolve().is_relative_to(Path(self.home).resolve()))

    def test_sync_runs_frozen_in_a_copy_of_the_fixture(self):
        _, tmp = self.prepare()
        lines = self.log.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        folder, args = lines[0].split(" ", 1)
        self.assertEqual(Path(folder).resolve(), (tmp / "project").resolve())
        self.assertEqual(args.split()[:2], ["sync", "--frozen"])
        self.assertTrue((tmp / "project" / "uv.lock").is_file())

    def test_missing_uv_is_a_value_error(self):
        self.env["PATH"] = str(self.bin)
        with self.assertRaises(ValueError) as cm:
            self.prepare()
        self.assertIn("uv is not on PATH", str(cm.exception))

    def test_missing_python_is_a_value_error(self):
        self.env["PATH"] = str(self.uvbin)
        with self.assertRaises(ValueError) as cm:
            self.prepare()
        self.assertIn("python3 is not on PATH", str(cm.exception))

    def test_a_failed_sync_is_a_value_error_with_its_last_line(self):
        with self.assertRaises(ValueError) as cm:
            self.prepare({**self.env, "FAKE_UV_MODE": "fail"})
        self.assertEqual(str(cm.exception), "uv sync failed: error: no network")

    def run_live(self, *extra, env=None):
        root = self.tmp / "runs"
        argv = ["--eval", "test_command", "--herd-tag", "HEAD", "--runs", "1", "--results", str(self.tmp / "out"),
                "--root", str(root), *extra]
        return invoke(argv, env=self.env if env is None else env), root

    def test_a_live_run_gets_the_offline_environment(self):
        (code, _, err), root = self.run_live()
        self.assertEqual(code, 0, err)
        lines = (root / "run-1" / "env.txt").read_text().splitlines()
        for want in ("UV_NO_SYNC=1", "UV_OFFLINE=1", "UV_NO_CACHE=1"):
            self.assertIn(want, lines)
        self.assertFalse(any(x.startswith("VIRTUAL_ENV=") for x in lines))
        self.assertFalse(any(x.startswith("UV_CACHE_DIR=") for x in lines))

    def test_a_missing_uv_refuses_before_the_fake_claude_starts(self):
        gitbin = self.tmp / "gitbin"  # the seed needs git; uv is not on PATH
        gitbin.mkdir()
        os.symlink(shutil.which("git"), gitbin / "git")
        env = {**self.env, "PATH": f"{gitbin}{os.pathsep}{self.bin}"}  # claude is on PATH, uv is not
        python = self.tmp / "py" / "bin"
        python.mkdir(parents=True)
        (python / "python3").write_text("")
        (code, _, err), root = self.run_live("--python", str(self.tmp / "py"), env=env)
        self.assertEqual(code, 2, err)
        self.assertTrue(err.startswith("refused: test_command: uv is not on PATH"), err)
        self.assertFalse((root / "run-1" / "env.txt").exists())
        self.assertFalse(root.exists())


class TestEvalFolder(unittest.TestCase):
    def test_the_scenario_is_one_fixed_shape(self):
        self.assertEqual((EVAL.kind, EVAL.runs, EVAL.cost_usd), ("scenario", 3, 0.05))
        self.assertIn("uv run pytest", EVAL.description)
        self.assertTrue(callable(EVAL.live_env))


if __name__ == "__main__":
    unittest.main()
