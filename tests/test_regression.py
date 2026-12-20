import os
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
