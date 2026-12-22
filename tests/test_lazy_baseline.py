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

    def stop_collection(self):
        """A test module that needs a missing package: pytest exits 2 and reports no test (sphinx-9367, 0.24.15)."""
        (self.root / "tests" / "test_needs.py").write_text("import no_such_package_x\n\n\ndef test_x():\n    pass\n")
        (self.root / "tests" / "test_n.py").write_text("import mod\n\n\ndef test_n():\n    assert mod.B == 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "needs")
        self.head, self.start = git(self.root, "rev-parse", "HEAD"), None
        self.record()

    def test_a_suite_that_stops_while_collecting_is_compared_by_file(self):
        self.stop_collection()
        self.assertTrue(r.run(self.root, self.record()["spec"])["stopped"])
        probs, result = self.done()
        self.assertEqual(probs, [])
        self.assertIn("its 3 test files ran by name", result["baseline"]["how"])
        self.assertIn("load in neither: tests/test_needs.py", result["baseline"]["how"])
        (self.root / "mod.py").write_text("A = 1\nB = 2\nOLD = 0\n")
        self.assertEqual(self.done()[0], ["existing test regressed: tests.test_m.T::test_b (failed)",
                                          "existing test regressed: tests.test_n::test_n (failed)"])

    def test_doctests_of_a_package_run_once(self):  # requests-5414 on 0.24.16: "duplicate test ID"
        (self.root / "pyproject.toml").write_text(
            "[tool.pytest.ini_options]\npythonpath = [\".\"]\naddopts = \"--doctest-modules\"\n")
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "__init__.py").write_text('""">>> 1\n1\n"""\n')
        (self.root / "pkg" / "a.py").write_text('""">>> 2\n2\n"""\n')
        self.stop_collection()
        probs, result = self.done()
        self.assertEqual(probs, [])
        self.assertIn("pkg.a::pkg.a", result["tests"])

    def test_a_file_the_change_stops_from_loading_is_a_regression(self):
        self.stop_collection()
        (self.root / "tests" / "test_n.py").write_text("import gone_y\n")
        probs = self.done()[0]
        self.assertIn("existing test regressed: tests.test_n::test_n (missing)", probs)

    def test_a_test_id_that_holds_the_checkout_path_is_the_same_test(self):  # requests-5414, 0.24.15
        (self.root / "tests" / "test_p.py").write_text(
            "import pytest\nimport mod\n\n\n@pytest.mark.parametrize('p', [__file__])\ndef test_p(p):\n    assert mod.A == 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "path")
        self.head, self.start = git(self.root, "rev-parse", "HEAD"), None
        self.record()
        self.assertEqual(self.done()[0], [])
        (self.root / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")
        self.assertIn("existing test regressed: tests.test_p::test_p[<checkout>/tests/test_p.py] (failed)", self.done()[0])

    def only_here(self, mod):
        """The verdict on a test that also fails here, in a suite pytest cannot list (one file does not load)."""
        (self.root / "tests" / "test_needs.py").write_text("import no_such_package_x\n")
        (self.root / "tests" / "test_n.py").write_text(
            "import os, mod\n\n\ndef test_n():\n    assert mod.A == 1 and not os.path.exists('BLOCKED')\n")
        (self.root / ".gitignore").write_text(".herd/\n__pycache__/\nBLOCKED\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "needs")
        start = r.lazy(self.root, git(self.root, "rev-parse", "HEAD"))
        (self.root / "BLOCKED").write_text("")
        (self.root / "mod.py").write_text(mod)
        return r.only_in_this_folder(self.root, start, ["existing test regressed: tests.test_n::test_n (failed)"])

    def test_only_in_this_folder_by_file(self):
        self.assertEqual(self.only_here("A = 1\nB = 1\nOLD = 5\n"), ["tests.test_n::test_n"])

    def test_only_in_this_folder_when_a_denied_file_stops_every_listing(self):  # sphinx-8595: `cert.pem`
        with mock.patch.object(r, "collect", return_value=None), mock.patch.object(r, "listed_files", return_value=set()):
            self.assertEqual(self.only_here("A = 1\nB = 1\nOLD = 5\n"), ["tests.test_n::test_n"])

    def test_the_file_of_a_test_id(self):
        for key, want in (("tests.test_m::test_a", "tests/test_m.py"), ("tests.test_m.T::test_a[x.y::z]", "tests/test_m.py"),
                          ("tests.gone::test_a", None), ("mod::mod.f", "mod.py")):
            self.assertEqual(r.file_of(key, self.root), want, key)

    def test_a_real_regression_by_file_is_kept(self):
        self.assertEqual(self.only_here("A = 2\nB = 1\nOLD = 5\n"), [])


class TestByFile(Repo):
    """check_by_file without pytest: what it refuses."""
    STOPPED = {"status": "unavailable", "stopped": True, "reason": "suite exited 2"}

    def by_file(self, listed, *runs):
        record = {"spec": {"select": "pytest", "timeout_s": 9}, "commit": self.head}
        with mock.patch.object(r, "listed_files", side_effect=listed), mock.patch.object(r, "run", side_effect=runs):
            return r.check_by_file(self.root, record, self.STOPPED)

    def test_no_result_stays_a_refusal(self):
        ok = {"status": "recorded", "tests": {"tests.test_m::test_a": "passed"}}
        bad = {"status": "recorded", "tests": {"tests.test_m::test_a": "failed"}}
        one = {"tests/test_m.py"}
        self.assertEqual(self.by_file([one, one], ok, ok)[0], [])
        for listed, runs in (([set(), set()], []), ([one, one], [self.STOPPED, ok]), ([one, one], [ok, self.STOPPED]),
                             ([one, one], [bad, bad])):  # nothing listed, no report, or nothing passed at start
            with self.subTest(runs=runs):
                probs = self.by_file(listed, *runs)[0]
                self.assertEqual(len(probs), 1)
                self.assertTrue(probs[0].startswith("regression check unavailable: suite exited 2; by file: "), probs)

    def test_a_file_listed_only_at_start_still_counts(self):
        base = {"status": "recorded", "tests": {"tests.test_m::test_a": "passed"}}
        now = {"status": "recorded", "tests": {"tests.test_m": "failed"}}
        self.assertIn("existing test regressed: tests.test_m::test_a (missing)",
                      self.by_file([set(), {"tests/test_m.py"}], now, base)[0])

    def test_a_case_with_two_errors_may_count_twice(self):  # a file that fails to load as a module and for doctests
        report = self.root / "r.xml"
        body = '<testcase classname="" name="t.a"><error/><error/></testcase><testcase classname="t.b" name="x"/>'
        for tests, errors, fine in ((3, 2, True), (2, 1, True), (4, 2, False), (3, 3, False)):
            with self.subTest(tests=tests, errors=errors):
                report.write_text(f'<testsuite tests="{tests}" errors="{errors}">{body}</testsuite>')
                if fine:
                    self.assertEqual(r._junit(report), {"t.a": "failed", "t.b::x": "passed"})
                else:
                    self.assertRaises(ValueError, r._junit, report)

    def test_checkout_path_leaves_the_ids(self):
        root = str(self.root)
        self.assertEqual(r._plain({f"t::a[{root}/x]": "passed"}, root), {"t::a[<checkout>/x]": "passed"})


class TestOnlyInThisFolder(Repo):
    """sphinx-8595 on 0.24.17: a sandbox denied a file the test reads in the project's folder only, so the test passed
    on the start commit's temporary checkout and failed on the finished code, whatever the change was."""
    here = "not __import__('os').path.exists('BLOCKED') and "  # BLOCKED is ignored by git: only this folder has it

    def setUp(self):
        super().setUp()
        self.write_tests({"test_a": self.here + "mod.A == 1", "test_b": "mod.B == 1"})
        (self.root / ".gitignore").write_text(".herd/\n__pycache__/\nBLOCKED\n")
        git(self.root, "commit", "-qam", "reads")
        self.head = git(self.root, "rev-parse", "HEAD")
        self.record()
        (self.root / "BLOCKED").write_text("")

    def suite(self):
        return herd._suite_problems(self.root, "t", self.start, None)

    def change(self, text):
        (self.root / "mod.py").write_text(text)

    def test_a_test_that_fails_only_here_does_not_refuse_and_is_named(self):
        self.change("A = 1\nB = 1\nOLD = 5\n")
        self.assertEqual(r.check_lazy(self.root, self.start)[0],
                         ["existing test regressed: tests.test_m.T.test_a (failed)"])
        probs, result = self.suite()
        self.assertEqual(probs, [])
        self.assertIn("fail only in this folder", result["baseline"]["how"])
        self.assertIn("tests.test_m.T.test_a", result["baseline"]["how"])

    def test_a_real_regression_of_the_same_test_is_still_refused(self):
        self.change("A = 2\nB = 1\nOLD = 0\n")
        self.assertEqual(self.suite()[0], ["existing test regressed: tests.test_m.T.test_a (failed)"])

    def test_a_real_regression_beside_it_is_still_refused(self):
        self.change("A = 1\nB = 2\nOLD = 0\n")
        self.assertEqual(self.suite()[0], ["existing test regressed: tests.test_m.T.test_b (failed)"])

    def test_a_regression_in_a_new_or_deleted_file_is_still_refused(self):
        (self.root / "BLOCKED").unlink()
        (self.root / "mod").mkdir()  # a new package hides mod.py
        (self.root / "mod" / "__init__.py").write_text("A = 1\nB = 2\n")
        (self.root / "mod.py").unlink()
        self.assertEqual(self.suite()[0], ["existing test regressed: tests.test_m.T.test_b (failed)"])

    def test_no_answer_keeps_the_refusal(self):
        self.change("A = 1\nB = 1\nOLD = 5\n")
        want = ["existing test regressed: tests.test_m.T.test_a (failed)"]
        with mock.patch.object(r, "changed_since", return_value=[]):  # git could not tell the changes
            self.assertEqual(r.only_in_this_folder(self.root, self.start, want), [])
        with mock.patch.object(r.shutil, "copy2", side_effect=PermissionError("denied")):
            self.assertEqual(r.only_in_this_folder(self.root, self.start, want), [])

    def test_a_flaky_test_is_still_refused(self):
        self.change("A = 1\nB = 1\nOLD = 5\n")
        (self.root / "BLOCKED").unlink()  # it passes here now
        self.assertEqual(r.only_in_this_folder(self.root, self.start,
                                               ["existing test regressed: tests.test_m.T.test_a (failed)"]), [])

    def test_a_project_in_a_subfolder_gets_its_siblings_changes(self):
        (self.root / "BLOCKED").unlink()
        top = self.root / "app"
        (top / "tests").mkdir(parents=True)
        (top / "tests" / "__init__.py").write_text("")
        (top / "tests" / "test_s.py").write_text(
            "import pathlib, unittest\n\n\nclass S(unittest.TestCase):\n    def test_s(self):\n"
            "        self.assertIn('B = 1', pathlib.Path('../mod.py').read_text())\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "app")
        start = r.lazy(top, git(self.root, "rev-parse", "HEAD"))
        self.change("A = 1\nB = 2\nOLD = 0\n")
        self.assertEqual(herd._suite_problems(top, "t", start, None)[0],
                         ["existing test regressed: tests.test_s.S.test_s (failed)"])


class ParallelRepo(Repo):
    def setUp(self):
        super().setUp()
        (self.root / "tests" / "test_n.py").write_text(
            "import unittest\n\n\nclass N(unittest.TestCase):\n    def test_n(self):\n        pass\n\n"
            "    def test_sub(self):\n        for i in range(2):\n            with self.subTest(i=i):\n"
            "                self.assertEqual(i, 0)\n")

    def adapter(self, jobs):
        with mock.patch.dict(os.environ, {"HERD_REGRESSION_JOBS": str(jobs)}):
            return r.run(self.root, r.plan(self.root))

    def write(self, name, body):
        (self.root / "tests" / name).write_text("import os, time, unittest\nfrom pathlib import Path\n\n\n" + body)


class TestParallelAdapter(ParallelRepo):
    """The adapter runs the whole suite one module per process (0.24.10) and reports the same ids as a serial run."""

    def test_parallel_and_serial_agree(self):
        serial, parallel = self.adapter(1), self.adapter(4)
        self.assertEqual(serial["status"], "recorded")
        self.assertEqual(parallel, serial)
        self.assertEqual(parallel["tests"]["tests.test_n.N.test_sub"], "failed")  # a failing subtest fails its test
        self.assertEqual(len(parallel["tests"]), 5)

    def test_an_import_error_in_one_module_is_no_report(self):
        (self.root / "tests" / "test_broken.py").write_text("import no_such_module_here\n")
        got = self.adapter(4)
        self.assertEqual(got["status"], "unavailable")

    def test_a_failure_that_does_not_hold_alone_is_not_kept(self):
        """A module with a failure runs again alone; a flake (here: fails on its first run only) does not refuse."""
        self.write("test_q.py", "class Q(unittest.TestCase):\n    def test_first_run_flakes(self):\n"
                   "        first = not Path('ran').exists()\n        Path('ran').touch()\n        self.assertFalse(first)\n")
        got = self.adapter(4)
        self.assertEqual(got["tests"]["tests.test_q.Q.test_first_run_flakes"], "passed")
        self.assertEqual(got["tests"]["tests.test_m.T.test_old"], "failed")  # a real failure holds alone

    def test_an_order_dependent_failure_in_one_module_still_fails(self):
        """The review's repro: a test that fails after the one before it in its module fails as in a serial run."""
        self.write("test_r.py", "COUNT = []\n\n\nclass R(unittest.TestCase):\n    def test_1_use(self):\n"
                   "        COUNT.extend([1, 1])  # the regression: registers twice\n\n"
                   "    def test_2_after(self):\n        self.assertLessEqual(len(COUNT), 1)\n")
        self.assertEqual(self.adapter(4)["tests"]["tests.test_r.R.test_2_after"], "failed")

    def test_a_doctest_runs_the_suite_serially(self):
        (self.root / "dt.py").write_text("def f():\n    \"\"\"\n    >>> 1 + 1\n    2\n    \"\"\"\n")
        self.write("test_d.py", "import doctest\nimport dt\n\n\ndef load_tests(loader, tests, ignore):\n"
                   "    tests.addTests(doctest.DocTestSuite(dt))\n    return tests\n")
        got = self.adapter(4)
        self.assertEqual((got["status"], got["tests"]), ("recorded", self.adapter(1)["tests"]))


class TestSerialFallbacks(ParallelRepo):
    def test_a_package_load_tests_runs_the_suite_serially(self):
        (self.root / "tests" / "__init__.py").write_text(
            "def load_tests(loader, tests, pattern):\n    import os\n    here = os.path.dirname(__file__)\n"
            "    suite = loader.discover(here, pattern=pattern or 'test*.py', top_level_dir=os.path.dirname(here))\n"
            "    return loader.suiteClass(t for t in suite if 'test_n' not in str(t))\n")
        serial, parallel = self.adapter(1), self.adapter(4)
        self.assertEqual(parallel, serial)
        self.assertNotIn("tests.test_n.N.test_n", parallel["tests"])  # the package dropped it

    def test_parallel_false_keeps_one_process(self):
        (self.root / "herd.toml").write_text("[regression]\nparallel = false\n")
        self.assertTrue(r.plan(self.root)["command"].startswith("HERD_REGRESSION_JOBS=1 "))
        self.assertEqual(r.run(self.root, r.plan(self.root))["tests"], self.adapter(1)["tests"])
        (self.root / "herd.toml").write_text('[regression]\nparallel = "no"\n')
        with self.assertRaises(ValueError):
            r.plan(self.root)


class TestMangle(unittest.TestCase):
    def test_pytest_junit_keys(self):
        self.assertEqual(r.mangle("tests/test_x.py::TestY::test_z[a-b::c]"), "tests.test_x.TestY::test_z[a-b::c]")
        self.assertEqual(r.mangle("test_x.py::test_z"), "test_x::test_z")


if __name__ == "__main__":
    unittest.main()


VERSION_TEST = """import json
import unittest
from pathlib import Path


class V(unittest.TestCase):
    def test_readme_names_the_version(self):
        version = json.loads(Path("VERSION.json").read_text())["version"]
        self.assertIn(version, Path("README.md").read_text())
"""


class TestFirstFiles(Repo):
    """0.24.11: the test files that name a changed docs or config file run before the whole suite. In the 0.24.10
    smoke, three runs bumped a version file but not the README and waited 1.5 to 3.5 minutes for the suite to say so."""

    def setUp(self):
        super().setUp()
        (self.root / "VERSION.json").write_text('{"version": "1.0"}\n')
        (self.root / "README.md").write_text("Version 1.0\n")
        (self.root / "tests" / "test_version.py").write_text(VERSION_TEST)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "version")
        self.head = git(self.root, "rev-parse", "HEAD")

    def test_a_regression_in_a_file_naming_the_changed_file_refuses_before_the_suite(self):
        self.record()
        (self.root / "VERSION.json").write_text('{"version": "1.1"}\n')
        whole = self.record()["spec"]["command"]
        with mock.patch.object(r, "run", wraps=r.run) as ran:
            probs, result = self.done()
        self.assertNotIn(whole, [c.args[1]["command"] for c in ran.call_args_list])  # the whole suite never ran
        self.assertEqual(probs, ["existing test regressed: tests.test_version.V.test_readme_names_the_version (failed)"])
        self.assertEqual(result["first"], ["tests.test_version"])

    def test_the_same_regression_from_the_whole_suite_when_nothing_names_the_file(self):
        self.record()
        (self.root / "tests" / "test_version.py").write_text(VERSION_TEST.replace('"VERSION.json"', '"VER" + "SION.json"'))
        git(self.root, "commit", "-qam", "the test no longer names the file")
        self.head, self.start = git(self.root, "rev-parse", "HEAD"), None
        self.record()
        (self.root / "VERSION.json").write_text('{"version": "1.1"}\n')
        probs, result = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_version.V.test_readme_names_the_version (failed)"])
        self.assertNotIn("first", result)

    def test_a_failure_already_there_at_start_does_not_refuse_and_the_suite_still_runs(self):
        (self.root / "README.md").write_text("no version\n")
        git(self.root, "commit", "-qam", "readme loses the version")
        self.head = git(self.root, "rev-parse", "HEAD")
        self.record()
        (self.root / "VERSION.json").write_text('{"version": "1.1"}\n')
        (self.root / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")  # a regression only the whole suite sees
        probs, result = self.done()
        self.assertEqual(probs, ["existing test regressed: tests.test_m.T.test_a (failed)"])
        self.assertNotIn("first", result)

    def test_a_failure_only_from_another_module_in_the_same_process_does_not_refuse(self):
        (self.root / "tests" / "test_leak.py").write_text(
            "import unittest, mod\n# README.md\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n"
            "        mod.FLAG = 1\n")
        (self.root / "tests" / "test_sees.py").write_text(
            "import unittest, mod\n# README.md, with more text so it sorts after the leak\n\n\n"
            "class B(unittest.TestCase):\n    def test_b(self):\n        self.assertFalse(getattr(mod, 'FLAG', 0))\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "leak")
        self.head = git(self.root, "rev-parse", "HEAD")
        self.record()
        (self.root / "README.md").write_text("Version 1.0, edited\n")
        self.assertEqual(r.check_first(self.root, self.record()), ([], None))  # each test file in its own process

    def test_a_test_file_the_suite_never_runs_is_not_run_first(self):
        (self.root / "tests" / "fixtures").mkdir()  # no __init__.py: unittest discovery skips it
        (self.root / "tests" / "fixtures" / "test_sample.py").write_text(
            "import unittest\n# VERSION.json\n\n\nclass S(unittest.TestCase):\n    def test_s(self):\n"
            "        self.fail('sample data')\n")
        self.record()
        (self.root / "VERSION.json").write_text('{"version": "1.0"}\n\n')
        (self.root / "README.md").write_text("Version 1.0\n\n")
        self.assertEqual(r.check_first(self.root, self.record()), ([], None))

    def test_a_slow_file_that_uses_up_the_budget_keeps_what_ran_before(self):  # herd-173 in the 0.24.11 smoke
        (self.root / "tests" / "test_zslow.py").write_text(
            "import time, unittest\n# VERSION.json" + " " * 400 + "\n\n\nclass Z(unittest.TestCase):\n"
            "    def test_z(self):\n        time.sleep(3)\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "slow")
        self.head = git(self.root, "rev-parse", "HEAD")
        self.record()
        (self.root / "VERSION.json").write_text('{"version": "1.1"}\n')
        with mock.patch.object(r, "QUICK_BUDGET", 1.2):
            probs, result = r.check_first(self.root, self.record())
        self.assertEqual(probs, ["existing test regressed: tests.test_version.V.test_readme_names_the_version (failed)"])
        self.assertEqual(result["first"][0], "tests.test_version")

    def test_which_files_run_first(self):
        spec = self.record()["spec"]
        self.assertEqual(r.first_files(self.root, spec, ["VERSION.json"]), ["tests.test_version"])
        self.assertEqual(r.first_files(self.root, spec, ["mod.py"]), [])  # code: the whole suite covers it
        self.assertEqual(r.first_files(self.root, spec, [".herd/tasks/t/VERSION.json"]), [])
        (self.root / "tests" / "test_big.py").write_text(VERSION_TEST + "#" * r.QUICK_SIZE)
        self.assertEqual(r.first_files(self.root, spec, ["VERSION.json"]), ["tests.test_version"])
        self.assertEqual(r.first_files(self.root, dict(spec, select="pytest"), ["VERSION.json"]),
                         ["tests/test_version.py"])
        self.assertEqual(r.first_files(self.root, {"command": "make test"}, ["VERSION.json"]), [])


class TestReuse(Repo):
    """0.24.11: `herd done` after a commit of files that already passed the suite does not run it again (herd-173 in
    the 0.24.10 smoke: 256 s twice)."""

    def setUp(self):
        super().setUp()
        herd.init_task(self.root, "t", "goal", quick_check="true")
        (self.root / "mod.py").write_text("A = 1\nB = 1\nOLD = 0\nNEW = 1\n")

    def done(self):
        result = {}
        with mock.patch.object(herd, "problems", return_value=[]):
            probs = herd.done_problems(self.root, "t", regression_result=result)
        (self.root / ".herd" / "tasks" / "t" / "regression.json").write_text(herd.json.dumps(result))  # as herd done
        return probs, result

    def test_a_commit_of_the_same_files_reuses_the_passing_run(self):
        self.assertEqual(self.done()[0], [])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "work")
        with mock.patch.object(herd.herd_regression, "check_lazy", side_effect=AssertionError("ran again")):
            probs, result = self.done()
        self.assertEqual(probs, [])
        self.assertTrue(result["reused_from"])

    def test_a_changed_file_runs_the_suite_again(self):
        self.assertEqual(self.done()[0], [])
        (self.root / "mod.py").write_text("A = 2\nB = 1\nOLD = 0\n")
        self.assertEqual(self.done()[0], ["existing test regressed: tests.test_m.T.test_a (failed)"])
        (self.root / "mod.py").write_text("A = 1\nB = 1\nOLD = 0\nNEW = 1\n")  # back as it passed: the refusal is not kept
        with mock.patch.object(herd.herd_regression, "check_lazy", wraps=herd.herd_regression.check_lazy) as ran:
            self.assertEqual(self.done()[0], [])
        self.assertEqual(ran.call_count, 1)

    def test_an_untracked_file_changes_what_the_suite_sees(self):
        before = r.fingerprint(self.root)
        (self.root / "tests" / "test_new.py").write_text("")
        self.assertNotEqual(r.fingerprint(self.root), before)
        (self.root / "tests" / "test_new.py").unlink()
        (self.root / ".herd" / "scratch").write_text("x")  # Herd's own state does not count
        self.assertEqual(r.fingerprint(self.root), before)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "work")
        self.assertEqual(r.fingerprint(self.root), before)

    def test_a_mode_change_or_a_submodule_counts(self):
        (self.root / "run.sh").write_text("#!/bin/sh\n")
        os.chmod(self.root / "run.sh", 0o755)
        before = r.fingerprint(self.root)
        os.chmod(self.root / "run.sh", 0o644)
        self.assertNotEqual(r.fingerprint(self.root), before)
        sub = self.root / "lib"
        sub.mkdir()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            git(sub, *cmd)
        (sub / "val.py").write_text("V = 1\n")
        git(sub, "add", "-A")
        git(sub, "commit", "-qm", "s")
        git(self.root, "add", "lib")  # a gitlink: its own changes are not in the lists, so no reuse at all
        self.assertIsNone(r.fingerprint(self.root))

    def test_a_project_in_a_subfolder_sees_its_unstaged_changes(self):
        top = self.root / "mono"
        (top / "pkg").mkdir(parents=True)
        git(top, "init", "-q")
        (top / "pkg" / "mod.py").write_text("A = 1\n")
        git(top, "add", "-A")
        before = r.fingerprint(top / "pkg")
        (top / "pkg" / "mod.py").write_text("A = 2\n")
        self.assertNotEqual(r.fingerprint(top / "pkg"), before)
        (top / "pkg" / "new.py").write_text("")
        self.assertNotEqual(r.fingerprint(top / "pkg"), before)
        (top / "pkg" / "new.py").unlink()
        (top / "shared.py").write_text("")  # a sibling the project's tests can read
        self.assertNotEqual(r.fingerprint(top / "pkg"), before)

    def test_an_assume_unchanged_file_stops_reuse(self):
        git(self.root, "update-index", "--assume-unchanged", "mod.py")  # git would not list an edit to it
        self.assertIsNone(r.fingerprint(self.root))

    def test_after_the_suite_the_added_test_files_do_not_run_again(self):
        with mock.patch.object(herd, "problems", return_value=[]) as rules:
            herd.done_problems(self.root, "t")
        self.assertEqual([c.kwargs.get("added_tests", True) for c in rules.call_args_list], [True, False])


class TestCheapRulesFirst(unittest.TestCase):
    """0.24.11: the added test files are the slowest rule; they run only when nothing cheaper refuses (herd-173 waited
    112 s for them before a changed criterion check refused it)."""

    def rules(self, status, **kw):
        ev = {"results": [{"id": "C1", "status": status, "text": "x"}], "route": "quick"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(herd, "load_evidence", return_value=ev), \
                mock.patch.object(herd, "_stale", return_value=False), \
                mock.patch.object(herd, "added_tests_failing", return_value=["added"]) as added:
            return herd.problems(tmp, "t", **kw), added.called

    def test_order(self):
        self.assertEqual(self.rules("failing"), (["C1 is failing: x"], False))
        self.assertEqual(self.rules("passing"), (["added"], True))
        self.assertEqual(self.rules("passing", added_tests=False), ([], False))
