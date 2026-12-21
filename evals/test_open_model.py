"""evals/open_model.py: checks the model server, sets Claude Code's environment and runs run.py. No model runs."""
import contextlib
import io
import json
import os
import shutil
import stat
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from evals import open_model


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

    def test_all_runs_every_suite_eval_but_the_proposed_ones(self):
        code, out, err = self.call("--eval", "all", "--runs", "1", "--dry-run")
        self.assertEqual(code, 0, err)
        names = [line[3:] for line in out.splitlines() if line.startswith("== ")]
        self.assertEqual(names, open_model.suite_evals())
        self.assertIn("task_init", names)
        self.assertNotIn("queue_design", names)
        self.assertIn("summary: ", out)
        self.assertNotIn("run-2:", out)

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

    def test_the_herd_setting_is_the_last_path_part(self):
        self.assertEqual(open_model.herd_setting("qwen/qwen4-35b-a3b"), "qwen4-35b-a3b")
        self.assertEqual(open_model.herd_setting("qwen4:35b-a3b-q4_K_M"), "qwen4:35b-a3b-q4_K_M")


if __name__ == "__main__":
    unittest.main()
