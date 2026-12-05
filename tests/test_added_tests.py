"""Issue #311: `herd done` refuses a task whose added or changed test file fails (rule added-tests-failing, group
evidence). The attacks of the design are the classes: BadInput, Collision, OneBadPart, Recount, Refusal, Readings."""
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.added_runner_case import run, warned
from tests.added_tests_case import FAIL, PASS, _write, git, named, problems
from scripts import herd

ROOT = Path(__file__).resolve().parent.parent
TEST_NAME = re.compile(r"^(test_.*|.*_test|.*\.test|.*_spec)\.py$")  # the structure of a test file, written out again


class BadInput(unittest.TestCase):
    def test_unreadable_files_are_refused_with_one_line_each(self):
        lines = problems({}, {"tests/test_syntax.py": "def (:\n", "tests/test_import.py": "import no_such_module_311\n",
                              "tests/test_bytes.py": b"\xff\xfe def (\n"})
        self.assertEqual(named(lines), ["tests/test_bytes.py", "tests/test_import.py", "tests/test_syntax.py"])
        self.assertTrue(all("Traceback" not in x for x in lines))

    def test_a_file_with_no_tests_is_not_a_failing_test(self):
        self.assertEqual(problems({}, {"tests/test_empty.py": ""}), [])

    def test_no_commit_at_init_says_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(herd.added_tests_failing(tmp, {}), [])


class Collision(unittest.TestCase):
    def test_same_name_in_two_folders_names_both_paths(self):
        lines = problems({}, {"a/test_x.py": FAIL, "b/test_x.py": FAIL})
        self.assertEqual(named(lines), ["a/test_x.py", "b/test_x.py"])


class OneBadPart(unittest.TestCase):
    def test_one_unrunnable_added_file_is_refused_among_passing_ones(self):
        lines = problems({}, {"tests/test_ok.py": PASS, "tests/test_broken.py": "def (:\n"})
        self.assertEqual(named(lines), ["tests/test_broken.py"])

    def test_the_refuses_program_refuses(self):
        r = subprocess.run([sys.executable, "tests/refuse_added_tests.py", "unrunnable"], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class Recount(unittest.TestCase):
    def test_named_files_equal_an_independent_recount(self):
        names = ["test_a.py", "x_test.py", "y.test.py", "z_spec.py", "helper.py", "conftest.py", "test_b.txt"]
        for seed in range(3):  # generated layouts: random depth, names, and mixes of pass and fail
            rng = random.Random(seed)
            added = {}
            for i in range(4):
                folder = "/".join(f"d{rng.randrange(3)}" for _ in range(rng.randrange(3)))
                added[f"{folder}/{rng.choice(names)}".lstrip("/")] = rng.choice([PASS, FAIL])
            lines = problems({"keep/test_old.py": PASS}, added)
            expected = sorted(p for p, t in added.items() if t == FAIL and TEST_NAME.match(Path(p).name)
                              and Path(p).name != "conftest.py")
            self.assertEqual(sorted(named(lines)), expected, f"seed {seed}")


class Refusal(unittest.TestCase):
    def test_refused_files_fail_when_run_and_passing_ones_do_not(self):
        added = {"tests/test_pass.py": PASS, "tests/test_fail.py": FAIL, "tests/test_pass2.py": PASS}
        with tempfile.TemporaryDirectory() as tmp:
            git(tmp, "init", "-q")
            git(tmp, "commit", "-q", "--allow-empty", "-m", "base")
            head = git(tmp, "rev-parse", "HEAD").strip()
            for path, text in added.items():
                _write(tmp, path, text)
            refused = named(herd.added_tests_failing(tmp, {"head": head}))
            for path in added:
                code = subprocess.run([sys.executable, path], cwd=tmp, capture_output=True).returncode
                self.assertEqual(code != 0, path in refused, path)


class PytestRepository(unittest.TestCase):
    """Issue #330: the repository's test command runs the added file; only a failing test refuses."""

    def test_detected_pytest_gets_the_command_plus_the_path(self):
        probs, warns, calls = run(add=[("tests/test_ok.py", "pass")])
        self.assertEqual((probs, warns, calls), ([], [], [["tests/test_ok.py"]]))

    def test_a_failing_pytest_file_is_refused_and_named_with_the_command(self):
        probs, warns, _ = run(add=[("tests/test_bad.py", "fail")])
        self.assertEqual((named(probs), warns), (["tests/test_bad.py"], []))
        self.assertIn("pytest tests/test_bad.py", probs[0])

    def test_herd_toml_command_wins_and_keeps_its_words(self):
        probs, _, calls = run(repo="plain", command="pytest -q -p x", add=[("tests/test_bad.py", "fail")])
        self.assertEqual(named(probs), ["tests/test_bad.py"])
        self.assertEqual(calls[0], ["-q", "-p", "x", "tests/test_bad.py"])

    def test_a_file_that_cannot_be_loaded_is_refused_and_one_with_no_tests_is_not(self):
        probs, warns, _ = run(add=[("tests/test_broken.py", "broken"), ("tests/test_none.py", "empty")])
        self.assertEqual((named(probs), warns), (["tests/test_broken.py"], []))

    def test_a_pytest_internal_or_usage_error_warns(self):
        probs, warns, _ = run(add=[("test_a.py", "exit3"), ("test_b.py", "exit4")])
        self.assertEqual((probs, warned(warns)), ([], ["test_a.py", "test_b.py"]))

    def test_a_path_with_a_space_and_a_shell_character_is_one_argument(self):
        probs, _, calls = run(add=[("a b;c/test_x.py", "fail")])
        self.assertEqual(len(probs), 1)
        self.assertEqual(calls[0], ["a b;c/test_x.py"])

    def test_a_command_that_does_not_name_pytest_keeps_the_unittest_runner(self):
        probs, warns, calls = run(command="python3 -m unittest", add=[("tests/test_bad.py", FAIL)])
        self.assertEqual((named(probs), warns, calls), (["tests/test_bad.py"], [], []))

    def test_a_repository_without_markers_keeps_the_unittest_runner(self):
        probs, _, calls = run(repo="plain", add=[("tests/test_bad.py", FAIL)])
        self.assertEqual((named(probs), calls), (["tests/test_bad.py"], []))


class UvRepository(unittest.TestCase):
    """Issue #332: the added-test command of a uv project; herd.toml [test] command still wins."""

    def command(self, toml=None, lock=True):
        with tempfile.TemporaryDirectory() as tmp:
            _write(tmp, "pyproject.toml", '[project]\nname = "x"\n')
            if lock:
                _write(tmp, "uv.lock", "version = 1\n")
            if toml is not None:
                _write(tmp, "herd.toml", toml)
            return herd._added_test_command(tmp)

    def test_detected_command_is_uv_run_pytest(self):
        self.assertEqual(self.command(), ("uv run pytest", None))
        self.assertEqual(self.command(lock=False), ("pytest", None))

    def test_herd_toml_command_wins_over_uv_lock(self):
        self.assertEqual(self.command('[test]\ncommand = "pytest -q"\n'), ("pytest -q", None))
        self.assertEqual(self.command('[test]\ncommand = "python3 -m unittest"\n'), ("python3 -m unittest", None))

    def test_a_bad_herd_toml_is_still_one_refusal_in_a_uv_repository(self):
        for toml in ("[test", "[test]\ncommand = 3\n", '[test]\ncommand = "a"\ncommand = "b"\n'):
            with self.subTest(toml=toml):
                cmd, problem = self.command(toml)
                self.assertIsNone(cmd)
                self.assertTrue(problem.startswith("herd.toml:") and "\n" not in problem, problem)

    def test_uv_run_pytest_names_pytest_so_the_pytest_runner_is_used(self):
        cmd, _ = self.command()
        self.assertTrue(any(Path(w).name == "pytest" for w in herd._command_words(cmd)))


class RunnerCannotStart(unittest.TestCase):
    """Issue #330: command not found, or the framework not importable: a warning naming file and command."""

    def check(self, command, **kw):
        probs, warns, _ = run(command=command, add=[("tests/test_bad.py", "fail")], **kw)
        self.assertEqual((probs, warned(warns)), ([], ["tests/test_bad.py"]))
        self.assertIn(f"{command or 'pytest'} tests/test_bad.py", warns[0])

    def test_pytest_not_on_path(self):
        self.check(None, pytest="absent")

    def test_a_runner_that_exits_1_even_for_version(self):
        self.check(None, pytest="nomodule")

    def test_the_module_is_not_importable(self):
        self.check(f"{sys.executable} -I -S -m pytest")  # -S: no site-packages, so no pytest

    def test_a_missing_wrapper_program(self):
        self.check("no-such-program-330 run pytest")

    def test_unittest_runner_and_a_file_importing_a_missing_pytest(self):
        body = "import sys\nsys.modules['pytest'] = None\nimport pytest\n"
        probs, warns, _ = run(repo="plain", add=[("tests/test_p.py", body)])
        self.assertEqual((probs, warned(warns)), ([], ["tests/test_p.py"]))

    def test_another_missing_module_is_still_refused(self):
        probs, warns, _ = run(repo="plain", add=[("tests/test_p.py", "broken")])
        self.assertEqual((named(probs), warns), (["tests/test_p.py"], []))


class RunnerBadSetting(unittest.TestCase):
    def test_each_bad_herd_toml_is_one_refusal_and_no_traceback(self):
        bad = [["[test"], ["test = 3"], ["[test]"], ["[test]", "command = 3"], ["[test]", 'command = " "'],
               ["[test]", 'command = "pytest"', 'command = "pytest"']]
        for lines in bad:
            with self.subTest(lines=lines):
                probs, _, calls = run(toml=lines, add=[("tests/test_ok.py", "pass")])
                self.assertEqual((len(probs), calls), (1, []))
                self.assertTrue(probs[0].startswith("herd.toml:"), probs)
                self.assertNotIn("\n", probs[0])

    def test_a_bad_setting_without_added_tests_says_nothing(self):
        self.assertEqual(run(toml=["test = 3"])[:2], ([], []))

    def test_the_refuses_programs_refuse(self):
        for mode in ("twice", "pytest-broken"):
            r = subprocess.run([sys.executable, "tests/refuse_added_tests.py", mode], cwd=ROOT,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class RunnerRecount(unittest.TestCase):
    def test_refused_warned_and_run_files_match_an_independent_recount(self):
        kinds = {"pass": None, "fail": "refused", "broken": "refused", "empty": None, "exit3": "warned"}
        for seed in range(3):
            rng = random.Random(seed)
            added = {f"d{rng.randrange(3)}/test_{i}.py": rng.choice(list(kinds)) for i in range(5)}
            probs, warns, calls = run(add=list(added.items()))
            self.assertEqual(sorted(named(probs)), sorted(f for f, k in added.items() if kinds[k] == "refused"), seed)
            self.assertEqual(sorted(warned(warns)), sorted(f for f, k in added.items() if kinds[k] == "warned"), seed)
            self.assertEqual(sorted(c[0] for c in calls if c != ["--version"]), sorted(added), seed)


class Readings(unittest.TestCase):
    def test_committed_add_is_refused(self):
        lines = problems({}, {}, committed={"tests/test_new.py": FAIL})
        self.assertEqual(named(lines), ["tests/test_new.py"])

    def test_uncommitted_add_is_refused(self):
        self.assertEqual(named(problems({}, {"tests/test_new.py": FAIL})), ["tests/test_new.py"])

    def test_committed_change_and_uncommitted_change_are_refused(self):
        self.assertEqual(named(problems({"tests/test_old.py": PASS}, {}, committed={"tests/test_old.py": FAIL})),
                         ["tests/test_old.py"])
        self.assertEqual(named(problems({"tests/test_old.py": PASS}, {"tests/test_old.py": FAIL})),
                         ["tests/test_old.py"])

    def test_all_passing_added_files_are_not_refused(self):
        self.assertEqual(problems({"tests/test_old.py": PASS}, {"tests/test_new.py": PASS}), [])

    def test_an_old_failing_test_the_task_did_not_touch_is_not_run(self):
        self.assertEqual(problems({"tests/test_old.py": FAIL}, {"tests/test_new.py": PASS}), [])


if __name__ == "__main__":
    unittest.main()
