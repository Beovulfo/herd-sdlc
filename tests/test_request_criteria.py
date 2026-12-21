"""0.21.3: every success criterion the request lists is a human criterion, or `herd done` refuses.

Found by the eval pilot (instance herd-118-verify-red-exit): the request listed three success criteria, the plan's
checks covered two, and `herd done` passed while the third (the skill text) was never built."""
import json
from unittest import mock

from scripts import herd
from tests.test_harness_rules import APP_CHECK, TASK, Base
from tests.test_herd_cli import unmark_owned

REQUEST = """Add f() to app.py.

## Success criteria
- It must return 1 for any call. check: a unit test
- README.md names f(). check: `grep -c "f()" README.md` prints 1

## When done
Nothing else changes.
"""
DOC_CHECK = "grep -q 'f()' README.md"
DOC = f'''
[[criteria]]
id = "C3"
text = "README.md names f()"
source = "human"
coverage = "Proves the name is in README.md; not what the text says about it"
check = {json.dumps(DOC_CHECK)}
'''
MISSING = "the request lists a success criterion that no human criterion quotes"


class TestRequestItems(Base):
    """request_items: the list under a success or acceptance criteria heading, and nothing else."""

    def test_the_listed_items_are_read(self):
        self.assertEqual(herd.request_items(REQUEST), [
            "It must return 1 for any call. check: a unit test",
            'README.md names f(). check: `grep -c "f()" README.md` prints 1'])

    def test_heading_forms_numbers_checkboxes_and_wrapped_lines(self):
        req = ("Intro.\n\n**Acceptance criteria:**\n\n1. The first one\n   wraps here.\n2) The second\n"
               "- [ ] A third\n  - a sub-point of the third\n\nAfter the list, a paragraph.\n- not an item\n")
        self.assertEqual(herd.request_items(req), [
            "The first one wraps here.", "The second", "[ ] A third - a sub-point of the third"])
        self.assertEqual(herd.request_items("### Success Criteria\n* one\n+ two\n# Next\n- three\n"), ["one", "two"])
        self.assertEqual(herd.request_items("Success criteria:\n- one\n"), ["one"])
        self.assertEqual(herd.request_items("## Success criteria\nEach must hold:\n\n- one\n"), ["one"])

    def test_no_list_means_no_items(self):
        for req in ("Add f() to app.py. It must return 1 for any call.",
                    "## Success criteria\nIt must return 1 for any call.\n",
                    "- a list with no heading\n- another\n",
                    "## Goal\nThe success criteria are below.\n- not under a heading\n", ""):
            self.assertEqual(herd.request_items(req), [], req)


class TestRequestCovered(Base):
    owned = False  # the --expect form, as test_herd_quality's verbatim tests

    def build(self, text, request=REQUEST, **init):
        herd.init_task(self.root, "t1", "Add f() to app.py", request=request, **init)
        (self.root / ".herd/tasks/t1/task.toml").write_text(text)
        unmark_owned(self.root, "t1")
        (self.root / "tests").mkdir(exist_ok=True)
        (self.root / "tests/test_app.py").write_text("import app\n")
        herd.verify(self.root, "t1")  # red: nothing built yet
        (self.root / "app.py").write_text("def f():\n    return 1\n")
        (self.root / "README.md").write_text("f() returns 1\n")
        self.log_attacks()
        return herd.verify(self.root, "t1")

    def test_a_listed_criterion_no_human_criterion_quotes_is_refused(self):
        ev = self.build(TASK)  # C1 quotes the first item; the README item has no criterion
        self.assertEqual(ev["request_uncovered"], ["README.md names f()."])  # 0.21.7: the sentence, not the item
        probs = [p for p in herd.problems(self.root, "t1") if MISSING in p]
        self.assertEqual(len(probs), 1)
        self.assertIn("README.md names f()", probs[0])
        p = self.cli("done")
        self.assertEqual(p.returncode, 1)
        self.assertIn(MISSING, p.stderr)
        self.assertIn("README.md names f()", herd.report(ev))

    def test_every_listed_criterion_quoted_is_not_refused(self):
        ev = self.build(TASK + DOC)
        self.assertEqual(ev["request_uncovered"], [])
        self.assertEqual(herd.problems(self.root, "t1"), [])

    def test_an_agent_proposed_criterion_does_not_cover_it(self):
        ev = self.build(TASK + DOC.replace('source = "human"', 'source = "agent-proposed"'))
        self.assertEqual(len(ev["request_uncovered"]), 1)
        self.assertIn(MISSING, " ".join(herd.problems(self.root, "t1")))

    def test_the_humans_drop_note_is_the_escape(self):
        self.build(TASK)
        herd.add_note(self.root, "t1", "human-change", "dropped by the human: README.md names f()")
        ev = herd.verify(self.root, "t1")
        self.assertEqual(ev["request_uncovered"], [])
        self.assertEqual(herd.problems(self.root, "t1"), [])

    def test_a_request_without_a_list_and_no_request_are_unchanged(self):
        ev = self.build(TASK, request="Add f() to app.py. It must return 1 for any call.")
        self.assertEqual(ev["request_uncovered"], [])
        self.assertEqual(herd.problems(self.root, "t1"), [])

    def test_the_fix_route_is_refused_too(self):
        fix = TASK.replace('goal = ', 'route = "fix"\ngoal = ', 1)
        with mock.patch.object(herd, "suite_guards", return_value=True):  # no passing guard check here
            ev = self.build(fix, fix_check=APP_CHECK)
        self.assertEqual(ev["route"], "fix")
        self.assertIn(MISSING, " ".join(herd.problems(self.root, "t1")))

    def test_herd_check_warns_before_the_build(self):
        herd.init_task(self.root, "t1", "Add f() to app.py", request=REQUEST)
        (self.root / ".herd/tasks/t1/task.toml").write_text(TASK)
        p = self.cli("check")
        self.assertIn(MISSING, p.stdout)
        self.assertIn("README.md names f()", p.stdout)
