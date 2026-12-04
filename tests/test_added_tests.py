"""Issue #311: `herd done` refuses a task whose added or changed test file fails (rule added-tests-failing, group
evidence). The attacks of the design are the classes: BadInput, Collision, OneBadPart, Recount, Refusal, Readings."""
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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
