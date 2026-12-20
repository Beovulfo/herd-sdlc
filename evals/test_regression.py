"""Issue #400: deterministic replays of the existing-suite false-done and no-regression patterns."""
import json
import tempfile
import unittest
from pathlib import Path

from tests.test_herd_cli import committed_repo, git, run_herd
from scripts import herd


class TestRegressionGate(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        committed_repo(self.root)
        (self.root / "tests").mkdir()
        (self.root / "tests/__init__.py").write_text("")
        (self.root / "value.py").write_text("value = 1\n")
        (self.root / "tests/test_existing.py").write_text(
            "import unittest\nfrom value import value\n"
            "class Existing(unittest.TestCase):\n"
            "    def test_retained(self): self.assertEqual(value, 1)\n"
            "    def test_already_failing(self): self.assertEqual(value, 99)\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "existing test suite")
        self.slug = "regression"
        self.task = self.root / ".herd/tasks" / self.slug

    def start(self):
        self.cli("init", self.slug, "Add a greeting", "--quick", "test -f greeting")
        self.cli("verify", expect=1)
        (self.root / "greeting").write_text("hello\n")

    def cli(self, *args, expect=0):
        result = run_herd(self.root, *args)
        self.assertEqual(result.returncode, expect, result.stdout + result.stderr)
        return result

    def test_pass_to_pass_regression_refuses_despite_green_criterion(self):
        self.start()
        (self.root / "value.py").write_text("value = 2\n")
        self.cli("verify")
        result = self.cli("done", expect=1)
        self.assertIn("existing test regressed: tests.test_existing.Existing.test_retained", result.stderr)
        self.assertTrue((self.root / ".herd/active").exists())
        self.assertTrue(herd.done_problems(self.root, self.slug))
        current = json.loads((self.task / "regression.json").read_text())
        self.assertEqual(current["tests"]["tests.test_existing.Existing.test_retained"], "failed")

    def test_existing_failures_do_not_block_completion(self):
        self.start()
        self.cli("verify")
        result = self.cli("done")
        self.assertIn("all baseline passes retained", result.stdout)
        self.assertFalse((self.root / ".herd/active").exists())
        self.assertIn("all baseline passes retained", (self.task / "evidence.md").read_text())

    def test_supervisor_independently_refuses(self):
        import subprocess
        import sys

        from scripts import herd_supervise

        self.start()
        (self.root / "value.py").write_text("value = 2\n")
        self.cli("verify")
        result = herd_supervise.run(herd, self.root, [sys.executable, "-c", "print('done')"],
                                    task=self.slug, stdio=subprocess.DEVNULL)
        self.assertEqual(result["verdict"], "incomplete")
        self.assertIn("existing test regressed:", " ".join(result["problems"]))
        self.assertEqual(result["attempts"][0]["regression"]["status"], "recorded")

    def test_green_suite_stays_green(self):
        tests = self.root / "tests/test_existing.py"
        tests.write_text(tests.read_text().replace("value, 99", "value, 1"))
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "green suite")
        self.start()
        self.cli("verify")
        result = self.cli("done")
        self.assertIn("all baseline passes retained", result.stdout)
