"""0.21.5: each human criterion has its own check, and a task with a recorded request has a human criterion.

Found by the 0.21.3 bug-track run on Haiku: 9 of 12 `herd done` passes were wrong. In herd-311, 325 and pr1 every
human criterion ran one module-wide command, so the evidence could not tell which criterion held, and the cases the
request named never got a test of their own. herd-50 had no human criterion at all, so nothing of the request was
frozen and the "at done" ask had no check."""
import json

from scripts import herd
from tests.test_harness_rules import APP_CHECK, TASK, Base
from tests.test_herd_cli import unmark_owned
from tests.test_request_criteria import DOC, DOC_CHECK, REQUEST

SHARED = "share one check"
SAME = TASK + DOC.replace(json.dumps(DOC_CHECK), json.dumps(APP_CHECK))  # C1 and C3 run one command
AGENT_ONLY = TASK.replace('source = "human"', 'source = "agent-proposed"')


class Checks(Base):
    owned = False

    def build(self, text, request=REQUEST, **init):
        herd.init_task(self.root, "t1", "Add f() to app.py", request=request, **init)
        (self.root / ".herd/tasks/t1/task.toml").write_text(text)
        unmark_owned(self.root, "t1")
        herd.verify(self.root, "t1")  # red: nothing built yet
        (self.root / "app.py").write_text("def f():\n    return 1\n")
        (self.root / "README.md").write_text("f() returns 1\n")
        self.log_attacks()
        return herd.verify(self.root, "t1")

    def test_two_human_criteria_with_one_check_are_refused(self):
        self.build(SAME)
        probs = [p for p in herd.problems(self.root, "t1") if SHARED in p]
        self.assertEqual(len(probs), 1)
        self.assertIn("C1, C3", probs[0])
        p = self.cli("done")
        self.assertEqual(p.returncode, 1)
        self.assertIn(SHARED, p.stderr)

    def test_spacing_does_not_hide_a_shared_check(self):
        self.build(TASK + DOC.replace(json.dumps(DOC_CHECK), json.dumps(APP_CHECK.replace(" ", "  "))))
        self.assertIn(SHARED, " ".join(herd.problems(self.root, "t1")))

    def test_own_checks_and_a_shared_agent_proposed_check_are_not_refused(self):
        self.build(TASK + DOC)
        self.assertEqual(herd.problems(self.root, "t1"), [])

    def test_an_agent_proposed_criterion_may_share_a_human_ones_check(self):
        extra = '\n[[criteria]]\nid = "C4"\ntext = "the module still imports"\nsource = "agent-proposed"\n' \
                f'check = {json.dumps(APP_CHECK)}\n'
        self.build(TASK + DOC + extra)
        self.assertEqual(herd.problems(self.root, "t1"), [])

    def test_a_recorded_request_with_no_human_criterion_is_refused(self):
        self.build(AGENT_ONLY, request="Add f() to app.py. It must return 1 for any call.")
        self.assertIn("no human criterion", " ".join(herd.problems(self.root, "t1")))

    def test_no_request_or_the_quick_route_needs_no_human_criterion(self):
        self.build(AGENT_ONLY, request=None)
        self.assertNotIn("no human criterion", " ".join(herd.problems(self.root, "t1")))

    def test_herd_check_warns_before_the_build(self):
        herd.init_task(self.root, "t1", "Add f() to app.py", request=REQUEST)
        (self.root / ".herd/tasks/t1/task.toml").write_text(SAME)
        p = self.cli("check")
        self.assertIn(SHARED, p.stdout)
        warn = herd.check_warnings({"criteria": []}, "Add f().")
        self.assertTrue(any("no human criterion" in w for w in warn))
        self.assertFalse(any("no human criterion" in w for w in herd.check_warnings({"route": "quick", "criteria": []},
                                                                                     "Add f().")))

    def test_the_rules_can_be_switched_off_in_a_benchmark(self):
        self.build(SAME)
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": "human-criteria"}):
            self.assertNotIn(SHARED, " ".join(herd.problems(self.root, "t1")))


    def test_narrowing_a_shared_check_after_the_first_verify_is_accepted(self):
        unit = "python3 -m unittest test_app"
        self.build(SAME.replace(json.dumps(APP_CHECK), json.dumps(unit)))  # the first verify froze C1, C3 sharing it
        (self.root / "test_app.py").write_text(
            "import unittest\nimport app\n\n\nclass TestC1(unittest.TestCase):\n    def test_one(self):\n"
            "        self.assertEqual(app.f(), 1)\n\n\nclass TestC3(TestC1):\n    pass\n")
        task = self.root / ".herd/tasks/t1/task.toml"
        text = task.read_text()
        at = text.rindex(json.dumps(unit))
        for check, refused in (("python3 -m unittest test_app.TestC3", False), ("python3 -m unittest -q test_app", True)):
            task.write_text(text[:at] + json.dumps(check) + text[at + len(json.dumps(unit)):])
            herd.verify(self.root, "t1")
            probs = " ".join(herd.problems(self.root, "t1"))
            self.assertNotIn(SHARED, probs if not refused else "")
            self.assertEqual("check of human criterion C3 changed" in probs, refused, check)


class Narrows(Base):
    def test_a_test_class_or_name_under_the_old_target_narrows_it(self):
        old = "python3 -m unittest tests.test_x"
        for new in ("python3 -m unittest tests.test_x.TestC1", "python3 -m unittest -q tests.test_x.TestC1.test_a",
                    "python3 -m unittest tests.test_x.TestA tests.test_x.TestB", "python3 -m unittest tests/test_x.py -k empty"):
            self.assertTrue(herd.narrows(old, new), new)
        for new in ("python3 -m unittest tests.test_y", "python3 -m unittest tests.test_x tests.test_y", "true",
                    "python3 -m unittest -q tests.test_x", old):
            self.assertFalse(herd.narrows(old, new), new)


class SharedGroups(Base):
    def test_output_flags_path_forms_and_cd_dot_do_not_hide_a_shared_check(self):
        base = "python3 -m unittest tests.test_x"
        for other in ("python3 -m unittest -q tests.test_x", "python -m unittest tests/test_x.py",
                      "cd . && python3 -m unittest -v tests.test_x", "python3.12  -m unittest tests.test_x && true"):
            crit = [{"id": "C1", "source": "human", "check": base}, {"id": "C2", "source": "human", "check": other}]
            self.assertEqual(herd.shared_human_checks(crit), [["C1", "C2"]], other)
        for other in ("python3 -m unittest tests.test_x.TestA", "python3 -m unittest -k empty tests.test_x",
                      "cd sub && python3 -m unittest tests.test_x"):
            crit = [{"id": "C1", "source": "human", "check": base}, {"id": "C2", "source": "human", "check": other}]
            self.assertEqual(herd.shared_human_checks(crit), [], other)

    def test_groups_in_order(self):
        crit = [{"id": "C1", "source": "human", "check": "a"}, {"id": "C2", "source": "human", "check": "b"},
                {"id": "C3", "source": "human", "check": " a "}, {"id": "C4", "source": "agent-proposed", "check": "b"},
                {"id": "C5", "source": "human", "check": ""}, {"id": "C6", "source": "human", "check": ""}]
        self.assertEqual(herd.shared_human_checks(crit), [["C1", "C3"]])
