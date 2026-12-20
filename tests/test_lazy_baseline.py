"""The lazy regression baseline (0.24.7): `herd init` no longer runs a suite Herd can select tests from. `herd done`
runs it once, then reruns on the start commit only the tests that do not pass now, so the gate stays as strict as a
baseline taken at init."""
import importlib.util
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd, herd_regression as r

CASE = """import unittest
import mod


class T(unittest.TestCase):
{body}
"""


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


class Repo(unittest.TestCase):
    """A git repository with a package-style unittest suite (the adapter Herd selects tests from)."""
    tests = {"test_a": "mod.A == 1", "test_b": "mod.B == 1", "test_old": "mod.OLD == 1"}  # test_old fails at start

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            git(self.root, *cmd)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "__init__.py").write_text("")
        self.write_tests(self.tests)
        (self.root / "mod.py").write_text("A = 1\nB = 1\nOLD = 0\n")
        (self.root / ".gitignore").write_text(".herd/\n__pycache__/\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.head = git(self.root, "rev-parse", "HEAD")
        self.start = None

    def write_tests(self, tests):
        body = "\n".join(f"    def {name}(self):\n        self.assertTrue({check})\n" for name, check in tests.items())
        (self.root / "tests" / "test_m.py").write_text(CASE.format(body=body))

    def record(self):
        """Taken as `herd init` takes it, before the agent's changes (it snapshots the tracked changes present)."""
        if self.start is None:
            self.start = r.lazy(self.root, self.head)
            self.assertEqual(self.start["status"], "lazy")
        return self.start

    def done(self):
        return r.check_lazy(self.root, self.record())


class TestLazyBaseline(Repo):
    def test_init_runs_no_suite(self):
        (self.root / "tests" / "test_slow.py").write_text(
            "import time, unittest\n\n\nclass S(unittest.TestCase):\n    def test_s(self):\n        time.sleep(5)\n")
        began = time.monotonic()
        herd.init_task(self.root, "t", "goal", quick_check="true")
        self.assertLess(time.monotonic() - began, 4)  # a baseline run would sleep 5 s
        record = herd.regression_baseline(self.root, "t")
        self.assertEqual((record["status"], record["commit"]), ("lazy", self.head))
        self.assertIn("taken at herd done", r.describe(record))

    def test_all_passing_but_the_old_failure_reruns_one_test(self):
        probs, result = self.done()
        self.assertEqual(probs, [])
        self.assertEqual(result["baseline"]["tests"], {"tests.test_m.T.test_old": "failed"})  # pre-existing: allowed
        self.assertIn("1 of 3 start tests rerun", result["baseline"]["how"])
        self.assertEqual(git(self.root, "worktree", "list").count("\n"), 0)  # the temporary worktree is gone

    def test_a_broken_test_is_a_regression(self):
        self.record()
        (self.root / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")
        probs, _ = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T.test_a (failed)"])

    def test_a_removed_or_skipped_test_is_a_regression(self):
        self.record()
        self.write_tests({"test_a": "mod.A == 1", "test_old": "mod.OLD == 1"})
        probs, _ = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T.test_b (missing)"])
        (self.root / "tests" / "test_m.py").write_text(CASE.format(body=(
            "    @unittest.skip('later')\n    def test_a(self):\n        pass\n\n    def test_b(self):\n        pass\n")))
        probs, _ = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T.test_a (skipped)"])

    def test_a_new_failing_test_is_refused(self):
        self.record()
        self.write_tests(dict(self.tests, test_new="mod.A == 3"))
        probs, _ = self.done()
        self.assertEqual(probs, ["test newly failing: tests.test_m.T.test_new (not in the baseline)"])

    def test_the_start_run_uses_the_start_code_not_an_install_of_the_checkout(self):
        self.record()
        (self.root / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")
        elsewhere = Path(self.temp.name) / "installed"  # an editable install that points at the modified checkout
        elsewhere.mkdir()
        (elsewhere / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(elsewhere)}):
            probs, _ = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T.test_a (failed)"])

    def test_done_refuses_a_regression_end_to_end(self):
        herd.init_task(self.root, "t", "goal", quick_check="true")
        (self.root / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")
        with mock.patch.object(herd, "problems", return_value=[]):
            probs = herd.done_problems(self.root, "t")
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T.test_a (failed)"])

    def test_unlistable_start_falls_back_to_the_whole_suite(self):
        self.record()
        (self.root / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")
        with mock.patch.object(r, "collect", return_value=None):
            probs, result = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T.test_a (failed)"])
        self.assertIn("the whole suite on start commit", result["baseline"]["how"])

    def test_without_git_worktrees_the_start_commit_comes_from_git_archive(self):
        self.record()
        (self.root / ".git" / "worktrees").write_text("")  # git cannot add a worktree, as under Claude Code's sandbox
        (self.root / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")
        probs, result = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T.test_a (failed)"])
        self.assertIn("2 of 3 start tests rerun", result["baseline"]["how"])
        with r.worktree(self.root, self.head) as cwd:
            self.assertEqual(git(cwd, "log", "--format=%s"), "start")  # a repository, for tests that read git
            self.assertEqual((cwd / "mod.py").read_text(), "A = 1\nB = 1\nOLD = 0\n")

    def test_a_custom_command_keeps_the_baseline_at_init(self):
        (self.root / "herd.toml").write_text('[regression]\ncommand = "true"\n')
        self.assertIsNone(r.lazy(self.root, self.head))
        self.assertIsNone(r.lazy(self.root, None))  # no commit to go back to


@unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest not installed")
class TestLazyPytest(Repo):
    def setUp(self):
        super().setUp()
        (self.root / "tests" / "__init__.py").unlink()
        (self.root / "pyproject.toml").write_text("[tool.pytest.ini_options]\npythonpath = [\".\"]\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "pytest")
        self.head = git(self.root, "rev-parse", "HEAD")
        self.record()

    def test_pytest_ids_select_the_same_tests(self):
        self.assertEqual(self.record()["spec"]["select"], "pytest")
        probs, result = self.done()
        self.assertEqual((probs, result["baseline"]["tests"]), ([], {"tests.test_m.T::test_old": "failed"}))
        (self.root / "mod.py").write_text("A = 1\nB = 2\nOLD = 0\n")
        probs, result = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T::test_b (failed)"])
        self.assertIn("2 of 3 start tests rerun", result["baseline"]["how"])


class TestMangle(unittest.TestCase):
    def test_pytest_junit_keys(self):
        self.assertEqual(r.mangle("tests/test_x.py::TestY::test_z[a-b::c]"), "tests.test_x.TestY::test_z[a-b::c]")
        self.assertEqual(r.mangle("test_x.py::test_z"), "test_x::test_z")


if __name__ == "__main__":
    unittest.main()
