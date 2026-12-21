"""0.24.13: every behaviour the request states under a Behaviour, Exact output or Requirements heading is quoted by a
criterion, and two stated behaviours do not share their checks (rule group request-spec).

Found by the 0.24.12 eval: 3 of 5 false dones left a behaviour the issue stated with no criterion (herd-137: the
text after the footer kept byte for byte; herd-199 and herd-330: a stated edge case), and `herd done` passed."""
import json

from scripts import herd
from tests.test_harness_rules import APP_CHECK, TASK, Base
from tests.test_herd_cli import unmark_owned

REQUEST = """Add f() to app.py.

## Behaviour the tests check
- f() returns 1. It never raises.
- README.md names f().

## Notes
- not a behaviour
"""
SPEC = f'''
[[criteria]]
id = "C3"
text = "f() returns 1. It never raises."
source = "agent-proposed"
check = {json.dumps(APP_CHECK)}

[[criteria]]
id = "C4"
text = "README.md names f()."
source = "agent-proposed"
check = "grep -q 'f()' README.md"
'''
MISSING = "the request states a behaviour that no criterion quotes"


class TestSpecItems(Base):
    def test_the_headings_that_count(self):
        for head in ("## Behaviour the hidden tests check (added)", "### Behavior", "## Exact output",
                     "## Requirements", "# **Requirement**"):
            self.assertEqual(herd.spec_items(f"{head}\n- one\n"), ["one"], head)
        for head in ("## Success criteria", "## Expected", "## Notes", "Behaviour:", "**Requirements**",
                     "## Behavioural notes"):
            self.assertEqual(herd.spec_items(f"{head}\n- one\n"), [], head)

    def test_uncovered_sentences_any_source_and_the_drop_note(self):
        task = {"criteria": [{"id": "C1", "text": "f() returns 1.", "source": "agent-proposed", "check": "x"}]}
        self.assertEqual(herd.request_spec_uncovered(task, REQUEST), ["It never raises.", "README.md names f()."])
        note = [{"kind": "human-change", "text": "dropped: It never raises. README.md names f()."}]
        self.assertEqual(herd.request_spec_uncovered(task, REQUEST, note), [])
        self.assertIsNone(herd.request_spec_uncovered(task, None))
        self.assertEqual(herd.request_spec_uncovered(task, "Add f(). It must return 1."), [])

    def test_two_behaviours_on_the_same_checks_are_shared(self):
        same = {"criteria": [{"text": "f() returns 1. It never raises.", "check": "python3 -m unittest tests.t"},
                             {"text": "README.md names f().", "check": "python3  -m unittest  tests.t -q"}]}
        self.assertEqual(herd.request_spec_shared(same, REQUEST), [["f() returns 1.", "README.md names f()."]])
        own = {"criteria": [{"text": "f() returns 1. It never raises.", "check": "python3 -m unittest tests.t.A"},
                            {"text": "README.md names f().", "check": "python3 -m unittest tests.t.B"}]}
        self.assertEqual(herd.request_spec_shared(own, REQUEST), [])


class TestSpecRefused(Base):
    owned = False

    def build(self, text):
        herd.init_task(self.root, "t1", "Add f() to app.py", request=REQUEST)
        (self.root / ".herd/tasks/t1/task.toml").write_text(text)
        unmark_owned(self.root, "t1")
        herd.verify(self.root, "t1")  # red
        (self.root / "app.py").write_text("def f():\n    return 1\n")
        (self.root / "README.md").write_text("f() returns 1\n")
        self.log_attacks()
        return herd.verify(self.root, "t1")

    def test_an_unquoted_behaviour_is_refused_and_warned(self):
        ev = self.build(TASK)
        self.assertEqual(len(ev["spec_uncovered"]), 3)
        self.assertIn(MISSING, " ".join(herd.problems(self.root, "t1")))
        self.assertTrue(any(MISSING in w for w in ev["warnings"]))
        self.assertIn(MISSING, herd.report(ev))

    def test_every_behaviour_quoted_with_its_own_check_is_not_refused(self):
        ev = self.build(TASK + SPEC)
        self.assertEqual((ev["spec_uncovered"], ev["spec_shared"]), ([], []))
        self.assertFalse([p for p in herd.problems(self.root, "t1") if "request states" in p or "request's stated" in p])
