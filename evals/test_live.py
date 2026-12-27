"""Live scenario runs with a fake `claude` first on PATH: N runs through run_leg, one JSON result, refusals before spend.

The fake writes its arguments and a stream-json log into the run folder. It never calls a model.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

from evals.test_runner import ROOT, head_version, invoke, make_evals

FAKE = """#!/bin/sh
# A fake claude for evals/test_live.py: records its arguments, then writes a stream-json log.
run_dir=$(dirname "$PWD")
printf '%s\\n' "$@" > "$run_dir/argv.txt"
echo $$ > "$run_dir/pid.txt"
case "$FAKE_CLAUDE" in
  sleep) sleep 30 ;;
  apierror)
    echo '{"type": "system", "subtype": "init", "model": "claude-haiku-5-5"}'
    echo '{"type": "result", "subtype": "success", "is_error": true, "terminal_reason": "api_error", "result": "API Error: 500"}' ;;
  noresult) echo '{"type": "system", "subtype": "init", "model": "claude-haiku-5-5"}' ;;
  *)
    mkdir -p .herd/tasks/hello
    echo 'goal = "hello"' > .herd/tasks/hello/task.toml
    cat <<'EOF'
{"type": "system", "subtype": "init", "model": "claude-haiku-5-5"}
{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "python3 /plugin/scripts/herd.py init"}}]}}
{"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok", "is_error": false}]}}
{"type": "result", "subtype": "success", "total_cost_usd": 0.05, "is_error": false}
EOF
    ;;
esac
"""


def head_sha():
    return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD^{commit}"], capture_output=True,
                          text=True, check=True).stdout.strip()


class LiveCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-eval-live-"))
        self.home, self.bin = self.tmp / "home", self.tmp / "bin"
        self.home.mkdir()
        self.bin.mkdir()
        fake = self.bin / "claude"
        fake.write_text(FAKE)
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.results, self.root = self.tmp / "results", self.tmp / "runs"
        self.env = {"PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}", "HOME": str(self.home),
                    "FAKE_CLAUDE": "ok"}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def live(self, *extra, env=None):
        argv = ["--eval", "task_init", "--herd-tag", "HEAD", "--results", str(self.results), "--root", str(self.root)]
        return invoke([*argv, *extra], env=self.env if env is None else env)

    def argv_of(self, n):
        return (self.root / f"run-{n}" / "argv.txt").read_text().splitlines()


class TestLiveRuns(LiveCase):
    def test_n_runs_use_haiku_the_plugin_and_a_budget_each(self):
        code, out, err = self.live("--runs", "2", "--max-usd", "1")
        self.assertEqual(code, 0, err)
        self.assertIn(f"root: {self.root.resolve()}", out)  # the runner prints the real path (macOS: /private/var)
        self.assertIn("task_init: 2/2 passed", out)
        for n in (1, 2):
            argv = self.argv_of(n)
            self.assertEqual(argv[argv.index("--model") + 1], "claude-haiku-5-5")
            self.assertIn("--plugin-dir", argv)
            self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "0.5")
            self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")

    def test_the_fixture_repo_is_the_baseline_commit(self):
        code, _, err = self.live("--runs", "1")
        self.assertEqual(code, 0, err)
        work = self.root / "run-1" / "work"
        self.assertTrue((work / "herd.toml").is_file())
        log = subprocess.run(["git", "-C", str(work), "log", "--format=%s"], capture_output=True, text=True).stdout
        self.assertEqual(log.split(), ["baseline"])

    def test_herd_models_names_an_open_model_in_the_runs_herd_toml(self):
        code, _, err = self.live("--runs", "1", "--model", "qwen4:35b-a3b-q4_K_M", "--herd-models", "qwen4")
        self.assertEqual(code, 0, err)
        argv = self.argv_of(1)
        self.assertEqual(argv[argv.index("--model") + 1], "qwen4:35b-a3b-q4_K_M")
        work = self.root / "run-1" / "work"
        self.assertEqual(tomllib.loads((work / "herd.toml").read_text())["models"], {"design": "qwen4", "build": "qwen4"})
        status = subprocess.run(["git", "-C", str(work), "status", "--porcelain", "--", "herd.toml"],
                                capture_output=True, text=True).stdout
        self.assertEqual(status, "", "herd.toml must be in the baseline commit")

    def test_herd_models_keeps_the_fixtures_other_tables(self):
        base = make_evals(self.tmp / "evals", {"floored": ("scenario", "a floor", 1, 0.1)})
        repo = base / "floored" / "fixture" / "repo"
        repo.mkdir()
        (repo.parent / "prompt.md").write_text("do the task\n")
        (repo / "herd.toml").write_text('[models]\ndesign = "haiku"\nbuild = "haiku"\n\n[floor]\nhigh = ["auth/**"]\n')
        code, _, err = invoke(["--eval", "floored", "--herd-tag", "HEAD", "--evals", str(base), "--results",
                               str(self.results), "--root", str(self.root), "--herd-models", "qwen4"], env=self.env)
        self.assertEqual(code, 0, err)
        cfg = tomllib.loads((self.root / "run-1" / "work" / "herd.toml").read_text())
        self.assertEqual(cfg, {"models": {"design": "qwen4", "build": "qwen4"}, "floor": {"high": ["auth/**"]}})

    def test_an_empty_herd_models_is_refused(self):
        code, _, err = self.live("--runs", "1", "--herd-models", " ")
        self.assertEqual(code, 2, err)
        self.assertIn("--herd-models needs one model name", err)
        self.assertFalse(self.root.exists())

    def test_the_result_json_records_the_tag_its_commit_and_the_cost(self):
        version = head_version()
        code, _, err = self.live("--runs", "2")
        self.assertEqual(code, 0, err)
        data = json.loads((self.results / version / "task_init.json").read_text())
        self.assertEqual((data["mode"], data["herd_version"], data["herd_ref"], data["model"]),
                         ("live", version, head_sha(), "claude-haiku-5-5"))
        self.assertEqual((data["passed"], data["total"]), (2, 2))
        self.assertAlmostEqual(data["cost_usd"], 0.1)
        self.assertEqual([r["run"] for r in data["runs"]], [1, 2])
        self.assertTrue(all(r["finished"] for r in data["runs"]))

    def test_a_commit_sha_works_as_the_herd_tag(self):
        sha = head_sha()
        code, _, err = invoke(["--eval", "task_init", "--herd-tag", sha, "--runs", "1", "--results", str(self.results),
                               "--root", str(self.root)], env=self.env)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads((self.results / head_version() / "task_init.json").read_text())["herd_ref"], sha)

    def test_a_run_that_times_out_is_killed_and_fails(self):
        self.env["FAKE_CLAUDE"] = "sleep"
        code, _, err = self.live("--runs", "1", "--timeout", "1")
        self.assertEqual(code, 0, err)
        run = json.loads((self.results / head_version() / "task_init.json").read_text())["runs"][0]
        self.assertEqual((run["passed"], run["finished"]), (False, False))
        self.assertIn("timed out", run["detail"])
        pid = int((self.root / "run-1" / "pid.txt").read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_a_terminated_runner_kills_its_runs(self):
        env = {**self.env, "FAKE_CLAUDE": "sleep"}
        proc = subprocess.Popen([sys.executable, str(ROOT / "evals" / "run.py"), "--eval", "task_init", "--herd-tag",
                                 "HEAD", "--results", str(self.results), "--root", str(self.root)],
                                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proc.kill)
        pidfile = self.root / "run-1" / "pid.txt"
        deadline = time.monotonic() + 10
        while not (pidfile.exists() and pidfile.read_text().strip()) and time.monotonic() < deadline:
            time.sleep(0.02)
        pid = int(pidfile.read_text())
        proc.terminate()
        self.assertEqual(proc.wait(timeout=10), 130)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_a_log_with_no_result_line_fails_unfinished(self):
        self.env["FAKE_CLAUDE"] = "noresult"
        code, _, err = self.live("--runs", "1")
        self.assertEqual(code, 0, err)
        run = json.loads((self.results / head_version() / "task_init.json").read_text())["runs"][0]
        self.assertEqual((run["passed"], run["finished"], run["ended"], run["subtype"]), (False, False, "cut off", None))

    def test_a_run_ended_by_a_server_error_says_so(self):
        self.env["FAKE_CLAUDE"] = "apierror"
        code, out, err = self.live("--runs", "1")
        self.assertEqual(code, 0, err)
        self.assertIn("(the run ended on an error, not by the model: api_error: API Error: 500)", out)
        run = json.loads((self.results / head_version() / "task_init.json").read_text())["runs"][0]
        self.assertEqual((run["passed"], run["finished"], run["ended"]), (False, True, "error"))

    def test_dry_run_prints_the_commands_and_writes_nothing(self):
        code, out, err = self.live("--runs", "2", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("run-2: cd", out)
        self.assertIn("dry run: nothing started", out)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.results.exists())


class TestLiveRefusals(LiveCase):
    def assert_refused(self, code, err, text):
        self.assertEqual(code, 2, err)
        self.assertTrue(err.startswith("refused: "), err)
        self.assertIn(text, err)
        self.assertFalse(self.root.exists(), "a refused live run must not create its root")
        self.assertFalse((self.root.parent / "runs" / "run-1").exists())

    def test_over_budget_starts_nothing(self):
        code, _, err = self.live("--runs", "21", "--max-usd", "1")
        self.assert_refused(code, err, "1.05 USD")
        self.assertIn("over --max-usd 1", err)

    def test_an_existing_result_is_refused_before_anything_starts(self):
        slot = self.results / head_version() / "task_init.json"
        slot.parent.mkdir(parents=True)
        slot.write_text("{}\n")
        code, _, err = self.live("--runs", "1")
        self.assertEqual(code, 2, err)
        self.assertIn("--overwrite", err)
        self.assertFalse(self.root.exists())
        self.assertEqual(slot.read_text(), "{}\n")

    def test_a_result_that_cannot_be_written_is_refused_before_anything_starts(self):
        a_file = self.tmp / "a-file"
        a_file.write_text("x\n")
        a_folder = self.tmp / "taken"
        (a_folder / head_version() / "task_init.json").mkdir(parents=True)
        for results, why in ((a_file, "not a writable folder"), (a_folder, "is a folder")):
            with self.subTest(results=results.name):
                code, _, err = invoke(["--eval", "task_init", "--herd-tag", "HEAD", "--results", str(results),
                                       "--overwrite", "--root", str(self.root)], env=self.env)
                self.assert_refused(code, err, why)

    def test_a_tag_that_is_not_in_the_repository_is_refused(self):
        code, _, err = invoke(["--eval", "task_init", "--herd-tag", "no-such-tag-336", "--results", str(self.results),
                               "--root", str(self.root)], env=self.env)
        self.assert_refused(code, err, "not a tag or commit")

    def test_claude_must_be_on_path(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        code, _, err = self.live("--runs", "1", env={**self.env, "PATH": str(empty)})
        self.assert_refused(code, err, "claude is not on PATH")

    def test_a_missing_prompt_is_refused(self):
        base = make_evals(self.tmp / "evals", {"prompted": ("scenario", "no prompt", 1, 0.1)})
        code, _, err = invoke(["--eval", "prompted", "--herd-tag", "HEAD", "--evals", str(base),
                               "--results", str(self.results), "--root", str(self.root)], env=self.env)
        self.assert_refused(code, err, "prompt.md")


if __name__ == "__main__":
    unittest.main()
