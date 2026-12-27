"""Rule red-broken-check (0.24.15): at the first verify, a failing check that could not run at all (a missing command
or module, a permission error) is refused before red.json is written, so the check can be repaired. On 0.24.14 such
checks were frozen as red and refused correct work at `herd done` (adv-duration-format, four history runs)."""
import json
import unittest
import unittest.mock

from scripts import herd
from tests.test_fix_route import PASS, TASK, FixBase


def task(check):
    return TASK.replace('route = "fix"\n', "").replace(
        json.dumps('python3 -c "import app; assert app.f() == 1"'), json.dumps(check), 1)


class Reason(unittest.TestCase):
    def test_each_broken_form_is_named(self):
        root = herd.Path("/nonexistent-root")
        cases = [
            (126, "sh: 1: ./run.sh: Permission denied", "exit 126"),
            (1, "mktemp: mkdtemp failed on /var/x/T/tmp.a: Operation not permitted", "Operation not permitted"),
            (1, "mktemp: failed to create directory", "mktemp"),
            (127, "bash: line 1: nope: command not found", "'nope'"),
            (127, "sh: 1: nope: not found", "'nope'"),
            (1, "ImportError: cannot import name 'herd' from 'scripts' (unknown location)", "unknown location"),
        ]
        for code, out, part in cases:
            with self.subTest(out=out):
                self.assertIn(part, herd.broken_reason(root, code, out) or "")

    def test_a_real_failure_is_not_broken(self):
        root = herd.Path("/nonexistent-root")
        for code, out in ((1, "AssertionError: 0 != 1"), (1, "ImportError: cannot import name 'g' from 'app'"),
                          (1, "ModuleNotFoundError: No module named 'app'"), (127, "sh: 1: ./prog: not found"),
                          (127, "bash: ./prog: No such file or directory"), (1, "")):
            with self.subTest(out=out):
                self.assertIsNone(herd.broken_reason(root, code, out))


class FirstVerify(FixBase):
    def test_a_check_with_a_missing_command_refuses_and_writes_nothing(self):
        herd.init_task(self.root, "t1", "Fix f", request="Fix f in app.py")
        (self.root / ".herd/tasks/t1/task.toml").write_text(task("no-such-command-herd-test"))
        with self.assertRaises(ValueError) as e:
            herd.verify(self.root, "t1")
        self.assertIn("first verify refused: a check could not run", str(e.exception))
        self.assertIn("C1:", str(e.exception))
        for f in ("red.json", "evidence.json", "frozen.json"):
            self.assertFalse((self.root / ".herd/tasks/t1" / f).exists(), f)

    def test_an_import_that_finds_only_a_folder_refuses_but_a_missing_name_is_red(self):
        herd.init_task(self.root, "t1", "Fix f", request="Fix f in app.py")
        (self.root / "scripts").mkdir()  # a folder, as in adv-duration-format, without the module
        toml = self.root / ".herd/tasks/t1/task.toml"
        toml.write_text(task('python3 -c "from scripts import herd"'))
        with self.assertRaises(ValueError):
            herd.verify(self.root, "t1")
        (self.root / "scripts").rmdir()
        toml.write_text(task('python3 -c "from app import g"'))  # the fix adds g: a real red
        herd.verify(self.root, "t1")
        red = json.loads((self.root / ".herd/tasks/t1/red.json").read_text())
        self.assertEqual(red["failing_ids"], ["C1"])

    def test_after_the_first_verify_a_broken_check_is_only_failing(self):
        herd.init_task(self.root, "t1", "Fix f", request="Fix f in app.py")
        toml = self.root / ".herd/tasks/t1/task.toml"
        toml.write_text(task(PASS.replace("import app", "import app; assert 0")))
        herd.verify(self.root, "t1")
        toml.write_text(task("no-such-command-herd-test"))
        herd.verify(self.root, "t1")  # no refusal: red.json exists, the evidence shows the failing check
        ev = json.loads((self.root / ".herd/tasks/t1/evidence.json").read_text())
        self.assertEqual(ev["results"][0]["status"], "failing")

    def test_the_benchmark_switch_turns_it_off(self):
        herd.init_task(self.root, "t1", "Fix f", request="Fix f in app.py")
        (self.root / ".herd/tasks/t1/task.toml").write_text(task("no-such-command-herd-test"))
        with unittest.mock.patch.dict("os.environ", {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": "red-first"}):
            herd.verify(self.root, "t1")
        self.assertTrue((self.root / ".herd/tasks/t1/red.json").exists())


if __name__ == "__main__":
    unittest.main()
