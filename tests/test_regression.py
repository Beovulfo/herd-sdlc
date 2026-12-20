import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import herd, herd_regression as r


class TestRegression(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def config(self, command, timeout=5):
        (self.root / "herd.toml").write_text(
            f'[regression]\ncommand = {command!r}\ntimeout_s = {timeout}\n')

    def test_default_no_suite_and_explicit_disable(self):
        self.assertEqual(r.baseline(self.root)["status"], "not-checked")
        (self.root / "herd.toml").write_text("[regression]\nenabled = false\n")
        self.assertEqual(r.baseline(self.root)["reason"], "disabled in herd.toml at init")

    def test_configured_junit_and_frozen_command(self):
        self.config('cp report.xml "$HERD_REGRESSION_REPORT"')
        path = self.root / "report.xml"
        path.write_text('<testsuite tests="1" failures="0"><testcase classname="a" name="b"/></testsuite>')
        base = r.baseline(self.root)
        self.assertEqual(base["tests"], {"a::b": "passed"})
        self.config("true")  # config changes after init cannot swap the command
        path.write_text('<testsuite tests="1"><testcase classname="a" name="b"><skipped/></testcase></testsuite>')
        problems, _ = r.compare(self.root, base)
        self.assertEqual(problems, ["existing test regressed: a::b (skipped)"])

    def test_missing_and_incomplete_report_block(self):
        self.config("true")
        base = r.baseline(self.root)
        self.assertEqual(base["status"], "unavailable")
        self.assertTrue(r.compare(self.root, base)[0])
        self.config('cp report.xml "$HERD_REGRESSION_REPORT"')
        (self.root / "report.xml").write_text('<testsuite tests="2"><testcase name="b"/></testsuite>')
        self.assertIn("incomplete", r.baseline(self.root)["reason"])

    @unittest.skipUnless(os.name == "posix", "POSIX shell")
    def test_timeout_and_invalid_config(self):
        self.config("sleep 10", timeout=1)
        self.assertIn("timed out", r.baseline(self.root)["reason"])
        self.config("true", timeout=0)
        with self.assertRaises(ValueError):
            r.baseline(self.root)

    def test_guard_protects_regression_report(self):
        self.assertIn("regression.json", herd.GUARD_STATE)

    def test_unparseable_and_exit_disagreement(self):
        self.config('cp report.xml "$HERD_REGRESSION_REPORT"')
        report = self.root / "report.xml"
        report.write_text("not XML")
        self.assertEqual(r.baseline(self.root)["status"], "unavailable")
        report.write_text('<testsuite><testcase name="b"><failure/></testcase></testsuite>')
        self.assertIn("disagrees", r.baseline(self.root)["reason"])

    def test_reuses_configured_pytest_command(self):
        config = self.root / "herd.toml"
        config.write_text('[test]\ncommand = "uv run pytest -q"\n')
        self.assertEqual(r.plan(self.root)["command"], 'uv run pytest -q --junitxml="$HERD_REGRESSION_REPORT"')
        config.write_text(config.read_text() + '[regression]\ncommand = "custom-suite"\n')
        self.assertEqual(r.plan(self.root)["command"], "custom-suite")

    def test_detects_uv_pytest_and_reports_unsupported_runner(self):
        (self.root / "pyproject.toml").write_text("")
        (self.root / "uv.lock").write_text("")
        (self.root / "test_app.py").write_text("")
        self.assertEqual(r.plan(self.root)["command"], 'uv run pytest --junitxml="$HERD_REGRESSION_REPORT"')
        (self.root / "herd.toml").write_text('[test]\ncommand = "make test"\n')
        self.assertEqual(r.plan(self.root)["status"], "not-checked")


class TestRebuild(unittest.TestCase):
    """A baseline that was unavailable at init is taken again at `herd done` from the start commit, never from the
    modified code, and kept in start.json."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            subprocess.run(["git", *cmd], cwd=self.root, check=True)
        (self.root / "ok").write_text("passed")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=self.root, check=True)
        self.head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True,
                                   text=True).stdout.strip()
        report = "<testsuite><testcase classname='a' name='b'/></testsuite>"
        fail = "<testsuite><testcase classname='a' name='b'><failure/></testcase></testsuite>"
        cmd = (f'if grep -q passed ok; then echo "{report}" > "$HERD_REGRESSION_REPORT"; exit 0; '
               f'else echo "{fail}" > "$HERD_REGRESSION_REPORT"; exit 1; fi')
        self.unavailable = {"spec": {"command": cmd, "timeout_s": 5, "format": "junit"}, "status": "unavailable",
                            "reason": "suite timed out after 5s"}

    def test_rebuilt_from_the_start_commit_and_compared(self):
        (self.root / "ok").write_text("broken")  # the agent's change breaks the existing test
        new = r.rebuild(self.root, self.unavailable, self.head)
        self.assertEqual((new["status"], new["tests"]), ("recorded", {"a::b": "passed"}))
        self.assertIn(self.head[:12], new["rebuilt"])
        self.assertEqual(r.compare(self.root, new)[0], ["existing test regressed: a::b (failed)"])
        self.assertEqual(subprocess.run(["git", "worktree", "list"], cwd=self.root, capture_output=True,
                                        text=True).stdout.count("\n"), 1)  # the temporary worktree is gone

    def test_done_keeps_the_rebuilt_baseline(self):
        d = herd._dir(self.root, "t")
        d.mkdir(parents=True)
        (d / "start.json").write_text(json.dumps({"head": self.head, "regression": self.unavailable}))
        got = herd._rebuild_baseline(self.root, "t", self.unavailable, None)
        self.assertEqual(got["status"], "recorded")
        self.assertEqual(herd.regression_baseline(self.root, "t"), got)

    def test_no_start_commit_or_a_second_failure_stays_a_refusal(self):
        self.assertIsNone(r.rebuild(self.root, self.unavailable, None))
        slow = dict(self.unavailable, spec=dict(self.unavailable["spec"], command="exit 3"))
        d = herd._dir(self.root, "t")
        d.mkdir(parents=True)
        (d / "start.json").write_text(json.dumps({"head": self.head, "regression": slow}))
        got = herd._rebuild_baseline(self.root, "t", slow, None)
        self.assertEqual(got["status"], "unavailable")
        self.assertIn("again on the start commit at herd done", got["reason"])
        self.assertTrue(r.compare(self.root, got)[0][0].startswith("regression baseline unavailable: "))

