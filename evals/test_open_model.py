"""evals/open_model.py: checks the model server, sets Claude Code's environment and runs run.py. No model runs."""
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from evals import open_model
from evals.test_runner import head_version


class Models(BaseHTTPRequestHandler):
    ids = ["qwen/qwen4-35b-a3b"]

    def log_message(self, *args):
        pass

    def do_GET(self):
        raw = json.dumps({"data": [{"id": i} for i in self.ids]}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class TestOpenModel(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Models)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-open-model-"))
        (self.tmp / "home").mkdir()
        (self.tmp / "bin").mkdir()
        fake = self.tmp / "bin" / "claude"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.env = {"PATH": f"{self.tmp / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}", "HOME": str(self.tmp / "home")}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = open_model.main(["--base-url", self.url, "--results", str(self.tmp / "results"), *argv], env=self.env)
        return code, out.getvalue(), err.getvalue()

    def test_dry_run_runs_task_init_on_the_model_with_herd_models(self):
        code, out, err = self.call("--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("Herd [models] design and build = 'qwen4-35b-a3b'", out)
        self.assertIn("--model qwen/qwen4-35b-a3b", out)
        self.assertIn("dry run: nothing started", out)
        self.assertFalse((self.tmp / "results").exists())

    def test_overwrite_replaces_an_earlier_result(self):
        slot = self.tmp / "results" / head_version() / "task_init.json"
        slot.parent.mkdir(parents=True)
        slot.write_text("{}\n")
        code, _, err = self.call("--dry-run")
        self.assertEqual(code, 2)
        self.assertIn("pass --overwrite to replace it", err)
        self.assertEqual(self.call("--dry-run", "--overwrite")[0], 0)
        self.assertEqual(slot.read_text(), "{}\n")  # a dry run replaces nothing
        code, _, err = self.call("--overwrite")  # the fake claude writes no result line: a failed run, but recorded
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(slot.read_text())["eval"], "task_init")

    def test_overwrite_with_ce_is_refused(self):
        with self.assertRaises(SystemExit) as stop:
            self.call("--ce", "smoke", "--overwrite", "--dry-run")
        self.assertEqual(stop.exception.code, 2)

    def test_all_runs_every_suite_eval_but_the_proposed_ones(self):
        code, out, err = self.call("--eval", "all", "--runs", "1", "--dry-run")
        self.assertEqual(code, 0, err)
        names = [line[3:] for line in out.splitlines() if line.startswith("== ")]
        self.assertEqual(names, open_model.suite_evals())
        self.assertIn("task_init", names)
        self.assertNotIn("queue_design", names)
        self.assertIn("summary: ", out)
        self.assertNotIn("run-2:", out)

    def test_ce_runs_the_tier_on_the_model_one_case_at_a_time(self):
        seen = []
        orig = open_model.subprocess.run
        open_model.subprocess.run = lambda argv, env: seen.append((argv, env)) or subprocess.CompletedProcess(argv, 0)
        try:
            code, _, err = self.call("--ce", "smoke", "--timeout", "3600", "--dry-run")
        finally:
            open_model.subprocess.run = orig
        self.assertEqual(code, 0, err)
        (argv, env), = seen
        self.assertTrue(argv[1].endswith("ce.py"))
        for flag, value in (("--tier", "smoke"), ("--model", "qwen/qwen4-35b-a3b"), ("--herd-models", "qwen4-35b-a3b"),
                            ("--jobs", "1"), ("--timeout", "3600")):
            self.assertEqual(argv[argv.index(flag) + 1], value)
        self.assertIn("--dry-run", argv)
        self.assertEqual(env["ANTHROPIC_BASE_URL"], self.url)
        self.assertEqual(env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "131072")

    def test_suite_passes_herd_models_to_each_leg_and_refuses_it_without_herd(self):
        from evals import suite
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = suite.main(["run", "--block", "history", "--herd-tag", "HEAD", "--model", "qwen/q", "--herd-models",
                               "q", "--runs", "1", "--instances", "herd-178-guard-subshell-push", "--dry-run"])
            plain = suite.main(["run", "--block", "history", "--model", "m", "--herd-models", "q", "--runs", "1",
                                "--dry-run"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("--herd-models q", out.getvalue())
        self.assertIn("suite-history-qwen_q.jsonl", out.getvalue())
        self.assertEqual(plain, 2)
        self.assertIn("--herd-models needs --herd-tag", err.getvalue())

    def test_a_model_the_server_does_not_list_is_refused(self):
        code, _, err = self.call("--model", "qwen/other", "--dry-run")
        self.assertEqual(code, 2)
        self.assertIn("does not list qwen/other", err)
        self.assertIn("qwen/qwen4-35b-a3b", err)

    def test_no_server_is_refused(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = open_model.main(["--base-url", "http://127.0.0.1:9", "--dry-run"], env=self.env)
        self.assertEqual(code, 2)
        self.assertIn("no model server", err.getvalue())

    def test_every_tier_and_subagent_go_to_the_model(self):
        env = open_model.model_env({"KEEP": "1"}, "m", "http://h:1/", "tok")
        self.assertEqual(env["ANTHROPIC_BASE_URL"], "http://h:1")
        self.assertEqual((env["ANTHROPIC_AUTH_TOKEN"], env["ANTHROPIC_API_KEY"], env["KEEP"]), ("tok", "", "1"))
        for tier in ("HAIKU", "SONNET", "OPUS", "FABLE"):
            self.assertEqual(env[f"ANTHROPIC_DEFAULT_{tier}_MODEL"], "m")
        self.assertEqual(env["CLAUDE_CODE_SUBAGENT_MODEL"], "m")
        self.assertEqual(env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "131072")
        self.assertEqual(open_model.model_env({}, "m", "u", "t", 65536)["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "65536")

    def test_no_setting_moves_compaction_earlier(self):
        for context in (65536, 131072, 262144):
            env = open_model.model_env({}, "m", "u", "t", context)
            self.assertFalse({"CLAUDE_CODE_AUTO_COMPACT_WINDOW", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"} & set(env))

    def test_a_context_that_would_compact_in_a_loop_is_refused(self):
        for argv in (("--eval", "red_first"), ("--eval", "finish"), ("--eval", "all"), ("--ce", "smoke")):
            with self.subTest(argv=argv):
                code, out, err = self.call(*argv, "--context", "65536", "--dry-run")
                self.assertEqual((code, out), (2, ""))
                self.assertIn("a 65536 context is too small", err)
                self.assertIn("at about 32536", err)

    def test_a_context_that_fits_runs(self):
        for argv in (("--eval", "red_first", "--context", "98304"), ("--eval", "task_init", "--context", "65536")):
            with self.subTest(argv=argv):
                self.assertEqual(self.call(*argv, "--dry-run")[0], 0)

    def test_the_herd_setting_is_the_last_path_part(self):
        self.assertEqual(open_model.herd_setting("qwen/qwen4-35b-a3b"), "qwen4-35b-a3b")
        self.assertEqual(open_model.herd_setting("qwen4:35b-a3b-q4_K_M"), "qwen4:35b-a3b-q4_K_M")


if __name__ == "__main__":
    unittest.main()
