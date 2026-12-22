"""Issue #288: the fix route (docs/designs/herd-fix-route.md). The route is a suggestion by structure, `herd init --fix`
starts a Haiku task, and the group `fix-route` refuses a fix that grows past the limit or whose red run proves nothing."""
import json
import os
import shutil
import unittest
from unittest import mock

from scripts import herd, herd_triage
from tests.test_harness_rules import Base, git

FAIL = 'python3 -c "import app; assert app.f() == 1"'
PASS = 'python3 -c "import app"'
TASK = f'''route = "fix"
goal = "Fix f"
test_budget = "x"
known_limits = "x"
inputs = []

[[criteria]]
id = "C1"
text = "f returns 1"
source = "agent-proposed"
check = {json.dumps(FAIL)}

[[criteria]]
id = "C2"
text = "app still imports"
source = "agent-proposed"
check = {json.dumps(PASS)}
'''


class FixBase(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        (herd.Path(cls.template.name) / "app.py").write_text("def f():\n    return 0\n")
        git(cls.template.name, "add", "-A")
        git(cls.template.name, "commit", "-q", "-m", "app")

    def fix(self, text=TASK):
        herd.init_task(self.root, "t1", "Fix f", fix_check=FAIL, request="Fix f in app.py")
        (self.root / ".herd/tasks/t1/task.toml").write_text(text)

    def grow(self, files, lines_each):
        for i in range(files):
            (self.root / f"mod{i}.py").write_text("x = 1\n" * lines_each)

    def fix_problems(self):
        return [p for p in herd.problems(self.root, "t1") if p.startswith("fix route")]


class TriageRoute(FixBase):
    def rec(self, text="Fix f", toml=""):
        return herd_triage.build_record("task", 0, text, {}, toml)

    def test_code_in_the_repository_gives_fix(self):
        route, why = herd_triage.suggest_route(self.rec(), ["app.py"])
        self.assertEqual(route, "fix")
        self.assertTrue(why)

    def test_no_code_a_floor_rule_or_a_broken_config_give_standard(self):
        self.assertEqual(herd_triage.suggest_route(self.rec(), [])[0], "standard")
        self.assertEqual(herd_triage.suggest_route(self.rec("Fix auth/x.py"), ["app.py"])[0], "standard")
        self.assertEqual(herd_triage.suggest_route(self.rec(toml='floor = "oops'), ["app.py"])[0], "standard")

    def test_cli_prints_a_second_line_and_json_key(self):
        out = self.cli("triage", "Fix f").stdout.splitlines()
        self.assertEqual(len(out), 2, out)
        self.assertTrue(out[0].startswith("risk: "))
        self.assertTrue(out[1].startswith("route: fix ("), out[1])
        self.assertIn("route", json.loads(self.cli("triage", "Fix f", "--json").stdout))

    def test_cli_says_standard_in_a_repository_without_code(self):
        git(self.root, "rm", "-q", "app.py")
        git(self.root, "commit", "-q", "-m", "rm")
        self.assertTrue(self.cli("triage", "Fix f").stdout.splitlines()[1].startswith("route: standard ("))


class FixInit(FixBase):
    def test_init_writes_a_fix_task_with_the_check_as_c1(self):
        herd.init_task(self.root, "t1", "Fix f", fix_check=FAIL, request="Fix f")
        task = herd.load_task(self.root, "t1")
        self.assertEqual(task["route"], "fix")
        self.assertEqual([(c["id"], c["source"], c["check"]) for c in task["criteria"]],
                         [("C1", "agent-proposed", FAIL)])
        self.assertEqual(herd.validate_task(task), [])
        start = json.loads((self.root / ".herd/tasks/t1/start.json").read_text())
        self.assertEqual(start["models"], {"design": "haiku", "build": "haiku"})
        self.assertIn("Models: design haiku, build haiku (fix route)", herd.routing(self.root, "t1")[0])

    def test_empty_check_and_high_floor_are_refused(self):
        with self.assertRaises(ValueError):
            herd.init_task(self.root, "t1", "Fix f", fix_check=" ")
        with self.assertRaises(ValueError):
            herd.init_task(self.root, "t1", "Fix f", fix_check=FAIL, request="Fix auth/session.py")
        with self.assertRaises(ValueError):
            herd.init_task(self.root, "t1", "Fix auth/session.py", fix_check=FAIL)
        self.assertFalse((self.root / ".herd/tasks/t1").exists())

    def test_an_explicit_models_key_wins(self):
        (self.root / "herd.toml").write_text('[models]\nbuild = "sonnet"\n')
        herd.init_task(self.root, "t1", "Fix f", fix_check=FAIL)
        self.assertEqual(herd.task_models(self.root, "t1"), {"design": "haiku", "build": "sonnet"})

    def test_cli_option_without_a_value_is_one_clear_message(self):
        p = self.cli("init", "t1", "Fix f", "--fix")
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn("--fix", p.stderr)
        p = self.cli("init", "t1", "Fix f", "--fix", " ")
        self.assertEqual(p.returncode, 1)
        self.assertIn("non-empty check", p.stderr)

    def test_cli_option(self):
        p = self.cli("init", "t1", "Fix f", "--fix", FAIL)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(herd.load_task(self.root, "t1")["route"], "fix")


class StandardGroupsApply(FixBase):
    refuses_first = True

    def test_the_owned_freeze_and_the_first_verify_refusals_apply(self):
        self.fix()
        self.assertTrue(herd._owned_marked(self.root, "t1", herd.load_task(self.root, "t1")))
        with self.assertRaises(ValueError) as e:
            herd.verify(self.root, "t1")
        self.assertIn("first verify refused", str(e.exception))


class DiffLimit(FixBase):
    def first_verify(self):
        self.fix()
        return herd.verify(self.root, "t1")

    def test_limit_is_constant_set_from_recorded_runs(self):
        self.assertEqual(herd.FIX_LIMIT, (5, 150))  # 0.18.1 runs: at most 4 code files and 115 added lines

    def test_within_the_limit_adds_no_refusal(self):
        self.first_verify()
        self.grow(5, 30)
        herd.verify(self.root, "t1")
        self.assertEqual(self.fix_problems(), [])

    def test_too_many_files_is_refused_with_the_way_out_and_warned_at_verify(self):
        self.first_verify()
        self.grow(6, 1)
        ev = herd.verify(self.root, "t1")
        text = " ".join(self.fix_problems())
        self.assertIn("6 code files", text)
        self.assertIn("reopen --standard t1", text)
        self.assertTrue(any("fix route" in w for w in ev["warnings"]), ev["warnings"])

    def test_the_numbers_are_the_ones_a_plain_count_gives(self):
        self.first_verify()
        self.grow(6, 7)  # 6 files, 6 * 7 = 42 lines, counted here with no help from herd
        herd.verify(self.root, "t1")
        self.assertIn("6 code files, 42 added lines (limit 5 and 150)", " ".join(self.fix_problems()))

    def test_too_many_added_lines_is_refused(self):
        self.first_verify()
        self.grow(1, 151)
        herd.verify(self.root, "t1")
        self.assertIn("151 added lines", " ".join(self.fix_problems()))

    def test_generated_images_do_not_use_the_fix_code_budget(self):
        self.first_verify()
        images = self.root / "docs/frontage"
        images.mkdir(parents=True)
        for i in range(30):
            (images / f"proof{i}.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.grow(2, 1)  # Only two actual code files were modified.
        evidence = herd.verify(self.root, "t1")
        self.assertEqual(self.fix_problems(), [])
        self.assertFalse(any("fix route" in warning for warning in evidence["warnings"]))

    def test_image_types_and_untracked_binary_files_are_not_code(self):
        self.first_verify()
        for extension in ("png", "jpg", "jpeg", "gif", "svg", "pdf", "webp"):
            (self.root / f"generated.{extension}").write_bytes(b"sample")
        (self.root / "generated.dat").write_bytes(b"\x01\x00\x02")
        self.grow(2, 1)
        herd.verify(self.root, "t1")
        self.assertEqual(self.fix_problems(), [])

    def test_data_files_in_docs_are_not_counted_even_if_text(self):
        self.first_verify()
        docs = self.root / "docs"
        docs.mkdir(exist_ok=True)
        for i in range(12):
            (docs / f"proof{i}.csv").write_text("a,b\n1,2\n")
        self.grow(2, 1)
        herd.verify(self.root, "t1")
        self.assertEqual(self.fix_problems(), [])

    def test_source_code_under_docs_still_counts(self):
        self.first_verify()
        docs = self.root / "docs"
        docs.mkdir(exist_ok=True)
        for i in range(6):
            (docs / f"mod{i}.py").write_text("x = 1\n")
        herd.verify(self.root, "t1")
        self.assertIn("6 code files", " ".join(self.fix_problems()))

    def test_tests_and_docs_do_not_count(self):
        self.first_verify()
        (self.root / "tests").mkdir()
        (self.root / "tests/test_x.py").write_text("x = 1\n" * 400)
        (self.root / "NOTES.md").write_text("x\n" * 400)
        herd.verify(self.root, "t1")
        self.assertEqual(self.fix_problems(), [])

    def test_unknown_size_fails_closed(self):
        self.fix()
        with mock.patch.object(herd, "task_changes", return_value=None):
            herd.verify(self.root, "t1")
        self.assertIn("cannot", " ".join(self.fix_problems()))

    def test_the_standard_route_has_no_limit(self):
        herd.init_task(self.root, "t1", "Fix f", request="Fix f in app.py")  # standard: no fix_check
        (self.root / ".herd/tasks/t1/task.toml").write_text(TASK.replace('route = "fix"\n', ""))
        herd.verify(self.root, "t1")
        self.grow(9, 40)
        herd.verify(self.root, "t1")
        self.assertEqual(self.fix_problems(), [])


class FixRed(FixBase):
    def test_a_red_run_with_no_failing_check_is_refused(self):
        self.fix(TASK.replace(FAIL.replace('"', '\\"'), PASS.replace('"', '\\"'), 1))
        herd.verify(self.root, "t1")
        self.assertIn("no check failed", " ".join(self.fix_problems()))

    def code_first(self, task=TASK):
        """The code came before the first verify, so no check was seen failing (pytest-7236, sympy-19954, 0.24.15)."""
        self.fix(task)
        (self.root / "app.py").write_text("def f():\n    return 1\n")
        herd.verify(self.root, "t1")
        self.assertIn("herd verify --counter", " ".join(self.fix_problems()))

    def counter(self):
        herd.add_note(self.root, "t1", "late-red", "the code came first")
        herd.verify(self.root, "t1")
        return herd.counter_check(self.root, "t1")

    def test_counter_shows_the_fix_when_the_code_came_first(self):
        self.code_first()
        self.assertEqual(self.counter()["proven"], ["C1"])
        self.assertEqual(self.fix_problems(), [])
        (self.root / "app.py").write_text("def f():\n    return 1  # edited\n")
        herd.verify(self.root, "t1")  # the proof is of the work it ran on, not of a later edit
        self.assertIn("no check failed", " ".join(self.fix_problems()))

    def test_counter_without_a_late_red_note_does_not_count(self):
        self.code_first()
        self.assertEqual(herd.counter_check(self.root, "t1")["proven"], ["C1"])
        self.assertIn("no check failed", " ".join(self.fix_problems()))

    def test_a_c1_that_passes_on_the_old_code_or_fails_in_any_copy_proves_nothing(self):
        only_here = f"test -d .herd && {FAIL}"  # fails in every copy: says nothing about the change
        no_tests = "python3 -c 'import app,sys; sys.exit(0 if app.f() else print(\"no tests ran in 0.01s\") or 5)'"
        for check in (PASS, only_here, no_tests):
            with self.subTest(check=check):
                self.code_first(TASK.replace(json.dumps(FAIL), json.dumps(check), 1))
                self.assertEqual(self.counter()["proven"], [])
                self.assertIn("no check failed", " ".join(self.fix_problems()))
                shutil.rmtree(self.root / ".herd/tasks/t1")
                (self.root / ".herd/active").unlink(missing_ok=True)
                (self.root / "app.py").write_text("def f():\n    return 0\n")

    def test_a_guard_check_that_failed_before_the_fix_too_may_be_narrowed(self):  # requests-5414, 0.24.15
        env = 'python3 -c "import no_such_module_x"'
        self.fix(TASK.replace(json.dumps(PASS), json.dumps(env), 1))
        self.suite("lazy")
        ev = herd.verify(self.root, "t1")
        self.assertEqual(herd.already_failing_lines(ev), [])  # before the fix: nothing to say yet
        (self.root / "app.py").write_text("def f():\n    return 1\n")
        lines = herd.already_failing_lines(herd.verify(self.root, "t1"))
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("C2 failed before the fix too"))

    ALL_FAIL = TASK.replace(PASS.replace('"', '\\"'), FAIL.replace('"', '\\"'), 1)

    def suite(self, status):
        path = self.root / ".herd/tasks/t1/start.json"
        start = json.loads(path.read_text())
        path.write_text(json.dumps(dict(start, regression={"status": status, "commit": start.get("head")})))

    def test_no_passing_check_refuses_the_first_verify_and_writes_no_red_run(self):
        self.fix(self.ALL_FAIL)
        with self.assertRaises(ValueError) as e:
            herd.verify(self.root, "t1")
        self.assertIn("first verify refused: fix route: no check passes now", str(e.exception))
        self.assertFalse((self.root / ".herd/tasks/t1/red.json").exists())
        self.assertFalse((self.root / ".herd/tasks/t1/evidence.json").exists())

    def test_the_refused_first_verify_can_be_cleared_by_adding_a_guard(self):
        self.fix(self.ALL_FAIL)
        with self.assertRaises(ValueError):
            herd.verify(self.root, "t1")
        (self.root / ".herd/tasks/t1/task.toml").write_text(TASK)  # C2 now passes before the fix
        herd.verify(self.root, "t1")
        red = json.loads((self.root / ".herd/tasks/t1/red.json").read_text())
        self.assertEqual((red["failed"], red["total"]), (1, 2))
        self.assertEqual(self.fix_problems(), [])

    def test_a_regression_suite_is_the_guard(self):
        for status in ("recorded", "lazy"):
            with self.subTest(status=status):
                self.fix(self.ALL_FAIL)
                self.suite(status)
                herd.verify(self.root, "t1")
                self.assertNotIn("no check passed", " ".join(self.fix_problems()))
                shutil.rmtree(self.root / ".herd/tasks/t1")
                (self.root / ".herd/active").unlink(missing_ok=True)

    def test_an_unavailable_suite_is_no_guard_and_an_old_red_run_is_still_refused_at_done(self):
        self.fix(self.ALL_FAIL)
        self.suite("unavailable")
        with self.assertRaises(ValueError):
            herd.verify(self.root, "t1")
        self.suite("lazy")  # a red run frozen with no passing check (before 0.24.13), then no suite
        herd.verify(self.root, "t1")
        self.suite("unavailable")
        self.assertIn("no check passed", " ".join(self.fix_problems()))

    def test_one_failing_and_one_passing_check_is_clean(self):
        self.fix()
        herd.verify(self.root, "t1")
        self.assertEqual(self.fix_problems(), [])


class FixGroup(FixBase):
    def test_the_new_refusals_form_one_group(self):
        self.assertIn("fix-route", herd.RULE_GROUPS)
        ids = [r for r, g, _ in herd.RULES if g == "fix-route"]
        self.assertGreaterEqual(len(ids), 3)

    def test_the_benchmark_switch_turns_the_group_off(self):
        self.fix()
        herd.verify(self.root, "t1")
        self.grow(6, 1)
        herd.verify(self.root, "t1")
        self.assertTrue(self.fix_problems())
        with mock.patch.dict(os.environ, {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": "fix-route"}):
            self.assertEqual(self.fix_problems(), [])


if __name__ == "__main__":
    unittest.main()
