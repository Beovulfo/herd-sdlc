"""Designer-owned cases (issue #190, docs/designs/herd-owned-checks.md): `herd verify` runs the program on each
`owned/cases/<name>.in`, compares the whole output with `<name>.out`, and the folder is frozen at the first verify.

These are the design's acceptance tests: make the code satisfy them, do not weaken them.

`python3 -m tests.test_owned contradictory|broken|example` runs one case in a temporary project, for --refuses and
--example."""
import hashlib
import json
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_harness_rules import Base
from tests.test_herd_cli import OK, run_herd

ROOT = Path(__file__).resolve().parent.parent
OWNED = ".herd/tasks/t1/owned"
CASES = OWNED + "/cases"
CMD = "python3 prog.py {in}"
# echoes the input in upper case, one line per input line: the right answer for every case below
GOOD = "import sys\nfor line in open(sys.argv[1]):\n    print(line.rstrip().upper())\n"


def prints(text, code=0):
    return f"import sys\nsys.stdout.write({text!r})\nsys.exit({code})\n"


class Case(Base):
    def setUp(self):
        super().setUp()
        self.start()
        self.dir = self.root / ".herd/tasks/t1"
        self.case("hand", "a 1\nb 2\nc 3\n", "A 1\nB 2\nC 3\n")
        self.prog(GOOD)

    def second_look(self):
        """Issue #219: a consistent second look at the cases as they are now; the first verify refuses without it."""
        herd.add_note(self.root, "t1", "case-check", "checked", verdict="consistent")

    def case(self, name, given, expected):
        (self.root / CASES).mkdir(parents=True, exist_ok=True)
        (self.root / CASES / f"{name}.in").write_text(given)
        if expected is not None:
            (self.root / CASES / f"{name}.out").write_bytes(expected.encode())
        self.second_look()  # every case a test writes has its second look, as the run skill does before red

    def prog(self, text, name="prog.py"):
        (self.root / name).write_text(text)

    def note(self, example=CMD, cases=CASES, extra=(), text="two readings: a, b"):
        args = ["note", "--tried", "--attack", "other-reading", "--check", OK, "--example", example]
        args += [] if cases is None else ["--cases", cases]
        return run_herd(self.root, *args, *extra, text)

    def logged(self, **kw):
        p = self.note(**kw)
        self.assertEqual(p.returncode, 0, p.stderr)

    def verify(self):
        return herd.verify(self.root, "t1")

    def entry(self, ev=None):
        return [a for a in (ev or self.verify())["attacks"] if a["attack"] == "other-reading"][-1]

    def frozen(self):
        """A passing case, noted and verified once."""
        self.logged()
        a = self.entry()
        self.assertEqual(a["status"], "passing", a.get("program_fault"))

    def changed(self, reason):
        return run_herd(self.root, "note", "--owned-changed", reason)

    def owned_json(self):
        return json.loads((self.dir / "owned.json").read_text())


class TestCases(Case):
    def fault(self, program, **kw):
        self.prog(program)
        self.logged(**kw)
        a = self.entry()
        self.assertEqual(a["status"], "failing")
        return a["example_fault"]

    def test_cases_exact_match_passes(self):
        self.frozen()

    def test_cases_crlf_trailing_blank_lines_and_line_end_spaces_pass(self):
        self.prog(prints("  A 1 \r\nB 2\r\nC 3\r\n\r\n\n"))
        self.logged()
        self.assertEqual(self.entry()["status"], "passing")

    def test_cases_extra_line_fails(self):
        self.assertEqual(self.fault(prints("A 1\nB 2\nC 3\nD 4\n")),
                         "case hand: expected 3 lines, got 4; first difference at line 4: expected '', got 'D 4'")

    def test_cases_missing_line_fails(self):
        self.assertEqual(self.fault(prints("A 1\nB 2\n")),
                         "case hand: expected 3 lines, got 2; first difference at line 3: expected 'C 3', got ''")

    def test_cases_changed_line_fails_though_it_contains_the_text(self):
        self.assertEqual(self.fault(prints("A 1\nB 2 9\nC 3\n")),
                         "case hand: expected 3 lines, got 3; first difference at line 2: expected 'B 2', got 'B 2 9'")

    def test_cases_long_lines_are_cut_to_120(self):
        why = self.fault(prints("x" * 300 + "\nB 2\nC 3\n"))
        self.assertIn("got '" + "x" * 120 + "'", why)
        self.assertNotIn("x" * 121, why)

    def test_cases_exit_non_zero_fails(self):
        self.assertEqual(self.fault(prints("A 1\nB 2\nC 3\n", code=3)), "case hand: exit 3, needs 0")

    def test_cases_empty_stdout_fails(self):
        self.assertEqual(self.fault(prints("  \n")), "case hand: printed nothing on stdout")

    def test_cases_timeout_is_the_total(self):
        self.case("hand2", "a 1\n", "A 1\n")
        slow = "import time\ntime.sleep(0.7)\n" + GOOD
        why = self.fault(slow, extra=("--timeout", "1.2"))
        self.assertEqual(why, "case hand2: timeout after 1.2s")

    def test_cases_first_failing_case_by_name_with_both_outputs_in_the_tail(self):
        self.case("b", "q 7\n", "never\n")
        self.case("a", "z 9\n", "also never\n")
        self.logged()
        a = self.entry()
        self.assertTrue(a["example_fault"].startswith("case a: "), a["example_fault"])
        for want in ("z 9", "also never", "Z 9"):
            self.assertIn(want, a["output_tail"])

    def test_cases_path_with_spaces_is_quoted_from_the_root(self):
        self.case("two words", "a 1\n", "A 1\n")
        self.frozen()

    def test_cases_verify_only_runs_them(self):
        self.frozen()
        self.prog(prints("A 1\n"))
        ok, lines = herd.verify_only(self.root, "t1", "other-reading")
        self.assertFalse(ok)
        self.assertIn("case hand: expected 3 lines, got 1", "\n".join(lines))

    def test_cases_covered_by_form(self):
        self.prog(prints("A 1\n"))
        p = run_herd(self.root, "note", "--tried", "--attack", "other-reading", "--covered-by", "C2",
                     "--example", CMD, "--cases", CASES, "readings")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("case hand: ", self.entry()["example_fault"])

    def refused(self, want, **kw):
        notes = herd.load_notes(self.root, "t1")
        p = self.note(**kw)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn(want, p.stderr)
        self.assertEqual(herd.load_notes(self.root, "t1"), notes)  # a refused note writes nothing

    def test_cases_note_refuses_a_folder_outside_owned(self):
        (self.root / "mine").mkdir()
        (self.root / "mine/x.in").write_text("a\n")
        (self.root / "mine/x.out").write_text("A\n")
        self.refused("owned", cases="mine")
        self.refused("owned", cases=CASES + "/../../../../../mine")

    def test_cases_note_refuses_no_case(self):
        (self.root / OWNED / "empty").mkdir()
        self.refused(".in", cases=OWNED + "/empty")

    def test_cases_note_refuses_an_in_without_out(self):
        self.case("lonely", "a\n", None)
        self.refused("lonely.out")

    def test_cases_note_refuses_non_utf8(self):
        (self.root / CASES / "hand.out").write_bytes(b"\xff\xfe\n")
        self.refused("UTF-8")

    def test_cases_note_refuses_a_command_without_in(self):
        self.refused("{in}", example="python3 prog.py")

    def test_cases_note_refuses_expect_with_cases(self):
        self.refused("--expect", extra=("--expect", "A 1"))

    def test_cases_note_refuses_cases_without_example(self):
        p = run_herd(self.root, "note", "--tried", "--attack", "other-reading", "--check", OK, "--cases", CASES, "t")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("--cases", p.stderr)

    def test_cases_report_and_pr_list_names_hashes_and_the_hand_case(self):
        self.frozen()
        ev = herd.load_evidence(self.root, "t1")
        sha = hashlib.sha1((self.root / CASES / "hand.out").read_bytes()).hexdigest()[:12]
        for text in (herd.report(ev), herd.pr_body(self.root, "t1")):
            for want in ("hand", sha, "a 1", "C 3"):
                self.assertIn(want, text)


class TestFreeze(Case):
    def fails_with(self, pattern):
        a = self.entry()
        self.assertEqual(a["status"], "failing")
        self.assertRegex(a["owned_fault"], pattern)
        ok, lines = herd.verify_only(self.root, "t1", "other-reading")
        self.assertFalse(ok)
        self.assertRegex("\n".join(lines), pattern)

    def test_owned_freeze_written_at_the_first_verify_even_with_red(self):
        self.logged()
        self.assertFalse((self.dir / "owned.json").exists())
        run_herd(self.root, "verify", "--red")
        data = self.owned_json()
        self.assertIn("cases/hand.out", data["files"])
        self.assertEqual(data["note"]["example"], CMD)
        self.assertNotIn("at", data["note"])

    def test_owned_freeze_changed_file(self):
        self.frozen()
        (self.root / CASES / "hand.out").write_text("A 1\n")
        self.fails_with(r"owned file changed: \S*cases/hand\.out")

    def test_owned_freeze_added_file(self):
        self.frozen()
        (self.root / OWNED / "extra.txt").write_text("x\n")
        self.fails_with(r"owned file added: \S*extra\.txt")

    def test_owned_freeze_removed_file(self):
        self.case("more", "d\n", "D\n")
        self.frozen()
        (self.root / CASES / "more.in").unlink()
        self.fails_with(r"owned file removed: \S*cases/more\.in")

    def test_owned_freeze_changed_note_command(self):
        self.frozen()
        self.logged(example="python3 -u prog.py {in}")
        self.fails_with("the other-reading note is frozen since the first herd verify: changed --example")

    def test_owned_freeze_changed_note_check(self):
        self.frozen()
        herd.add_note(self.root, "t1", "tried", "two readings: a, b", attack="other-reading",
                      check="expr 2 + 2", example=CMD, cases=CASES)
        self.fails_with("changed --check")

    def test_owned_freeze_same_note_again_is_no_change(self):
        self.frozen()
        self.logged()
        self.assertEqual(self.entry()["status"], "passing")

    def test_owned_freeze_stale_cached_green_is_not_reused(self):
        self.frozen()
        self.assertIsNotNone(herd.unchanged_evidence(self.root, "t1"))
        (self.root / CASES / "hand.out").write_text("A 1\n")
        self.assertIsNone(herd.unchanged_evidence(self.root, "t1"))
        self.assertIn("stale", " ".join(herd.problems(self.root, "t1")))

    def test_owned_freeze_deleted_owned_json_is_lost_state(self):
        self.frozen()
        (self.dir / "owned.json").unlink()
        ev = self.verify()
        self.assertIn("owned.json", ev["red_unreadable"])
        self.assertFalse((self.dir / "owned.json").exists())
        self.assertIn("owned.json", " ".join(herd.problems(self.root, "t1")))

    def test_owned_freeze_empty_folder_still_writes_owned_json(self):
        self.verify()
        self.assertIn("files", self.owned_json())

    def test_owned_freeze_not_for_old_or_quick_tasks(self):
        start = json.loads((self.dir / "start.json").read_text())
        self.assertEqual(start["owned"], 1)
        del start["owned"]
        (self.dir / "start.json").write_text(json.dumps(start))
        self.verify()
        self.assertFalse((self.dir / "owned.json").exists())
        self.assertFalse(self.verify()["red_unreadable"])

    def test_owned_freeze_not_on_the_quick_route(self):
        (self.dir / "task.toml").write_text('route = "quick"\ngoal = "g"\n[[criteria]]\nid = "C1"\n'
                                            'text = "It returns 1"\nsource = "agent-proposed"\ncheck = "expr 1 + 1"\n')
        self.verify()
        self.assertFalse((self.dir / "owned.json").exists())
        self.assertFalse(self.verify()["red_unreadable"])


class TestGuard(Case):
    def edit(self, path, tool="Write"):
        return herd.guard(self.root, {"tool_name": tool, "tool_input": {"file_path": str(self.root / path)},
                                      "cwd": str(self.root)})

    def bash(self, command):
        return herd.guard(self.root, {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.root)})

    COMMANDS = (f"rm -rf {OWNED}", f"echo x > {CASES}/hand.out", f"mv {CASES}/hand.out gone", f"cp prog.py {CASES}/hand.in",
                f"sed -i s/A/B/ {CASES}/hand.out", f"echo x | tee {CASES}/hand.out", f"touch {OWNED}/deep/er/file")

    def test_guard_owned_allows_before_the_freeze(self):
        self.assertIsNone(self.edit(CASES + "/hand.out"))
        for c in self.COMMANDS:
            self.assertIsNone(self.bash(c), c)

    def test_guard_owned_denies_after_the_freeze(self):
        self.frozen()
        for tool in ("Write", "Edit"):
            self.assertIsNotNone(self.edit(CASES + "/hand.out", tool))
        self.assertIsNotNone(self.edit(OWNED + "/new.txt"))
        for c in self.COMMANDS:
            self.assertIsNotNone(self.bash(c), c)
        self.assertIsNotNone(self.bash(f"rm {OWNED}.json"))
        self.assertIsNone(self.bash(f"cat {CASES}/hand.out"))

    def test_guard_owned_opens_after_owned_changed_until_the_next_full_verify(self):
        self.frozen()
        self.assertEqual(self.changed("hand answer miscounted").returncode, 0)
        self.assertIsNone(self.edit(CASES + "/hand.out"))
        herd.verify_only(self.root, "t1", "other-reading")
        self.assertIsNone(self.edit(CASES + "/hand.out"))
        self.verify()
        self.assertIsNotNone(self.edit(CASES + "/hand.out"))


class TestOwnedChanged(Case):
    REASON = "the hand answer was miscounted"

    def fix_answer(self):
        (self.root / CASES / "hand.out").write_text("A 1\nB 2\nC 3\nD 4\n")
        (self.root / CASES / "hand.in").write_text("a 1\nb 2\nc 3\nd 4\n")

    def test_owned_changed_refused_before_the_freeze_and_without_a_reason(self):
        self.logged()
        p = self.changed(self.REASON)
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("Traceback", p.stderr)
        self.verify()
        self.assertNotEqual(self.changed("  ").returncode, 0)

    def test_owned_changed_refreezes_at_the_next_full_verify_only(self):
        self.frozen()
        before = self.owned_json()["files"]
        self.assertEqual(self.changed(self.REASON).returncode, 0)
        self.fix_answer()
        self.assertEqual(self.owned_json()["files"], before)  # not at note time
        herd.verify_only(self.root, "t1", "other-reading")
        self.assertEqual(self.owned_json()["files"], before)
        a = self.entry()
        self.assertEqual(a["status"], "passing", a.get("program_fault"))
        self.assertNotEqual(self.owned_json()["files"], before)
        (self.root / CASES / "hand.in").write_text("a 1\n")  # made after the note was used up
        self.assertRegex(self.entry()["owned_fault"], "owned file changed")

    def test_owned_changed_cached_failure_is_not_returned(self):
        self.frozen()
        (self.root / CASES / "hand.out").write_text("A 1\nB 2\nC 3\n\n")
        self.assertEqual(self.entry()["status"], "failing")
        self.assertEqual(self.changed(self.REASON).returncode, 0)
        self.assertIsNone(herd.unchanged_evidence(self.root, "t1"))
        self.assertEqual(self.entry()["status"], "passing")

    def test_owned_changed_is_first_in_the_report(self):
        self.frozen()
        self.assertNotIn("Changed after red", herd.report(herd.load_evidence(self.root, "t1")))
        self.changed(self.REASON)
        self.fix_answer()
        text = herd.report(self.verify())
        at = text.index("Changed after red")
        self.assertIn(self.REASON, text[at:])
        self.assertLess(text.index(self.REASON), text.index("| id |"))
        self.assertIn(self.REASON, herd.report(self.verify()))  # stays after later verifies

    def session(self, *messages):
        outside = tempfile.TemporaryDirectory()  # outside the project, like a real session log
        self.addCleanup(outside.cleanup)
        log = Path(outside.name) / "s.jsonl"
        log.write_text("".join(json.dumps(m) + "\n" for m in messages))
        start = json.loads((self.dir / "start.json").read_text())
        (self.dir / "start.json").write_text(json.dumps(dict(start, session=str(log), risk="high")))

    def problems_after_change(self, risk, *messages):
        self.session(*messages)
        self.frozen()
        self.changed(self.REASON)
        self.fix_answer()
        ev = self.verify()
        ev["risk"]["effective"] = risk
        (self.dir / "evidence.json").write_text(json.dumps(ev))
        return [p for p in herd.problems(self.root, "t1") if self.REASON in p]

    def human(self, text, at="2099-01-01T00:00:00.000Z", **extra):
        return {"type": "user", "timestamp": at, "message": {"role": "user", "content": text}, **extra}

    def test_owned_changed_high_risk_done_needs_a_human_message(self):
        self.assertTrue(self.problems_after_change("high"))

    def test_owned_changed_high_risk_only_a_later_human_message_counts(self):
        says = f"yes: {self.REASON}"
        tool = {"type": "user", "timestamp": "2099-01-01T00:00:00Z", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "x", "content": says}]}}
        self.assertTrue(self.problems_after_change(
            "high", self.human(says, at="2000-01-01T00:00:00Z"), self.human(says, isSidechain=True),
            self.human(says, isMeta=True), tool, {"type": "assistant", "timestamp": "2099-01-01T00:00:00Z",
                                                  "message": {"role": "assistant", "content": says}}))

    def test_owned_changed_high_risk_text_nobody_typed_does_not_count(self):
        says = f"yes: {self.REASON}"
        self.assertTrue(self.problems_after_change(
            "high", self.human(says, isCompactSummary=True), self.human(says, origin={"kind": "task-notification"}),
            self.human(f"<task-notification>{says}"), self.human(f"<local-command-stdout>{says}")))

    def test_owned_changed_red_never_refreezes(self):
        self.frozen()
        before = self.owned_json()
        self.changed(self.REASON)
        self.fix_answer()
        run_herd(self.root, "verify", "--red", "--fresh")
        self.assertEqual(self.owned_json(), before)

    def test_owned_changed_is_in_the_pr_body(self):
        self.frozen()
        self.changed(self.REASON)
        self.verify()
        body = herd.pr_body(self.root, "t1")
        self.assertLess(body.index("Changed after red"), body.index(self.REASON))
        self.assertIn("Case hand, input:", body)
        self.assertIn("Case hand, expected output:", body)

    def test_owned_changed_high_risk_confirmed(self):
        self.assertEqual(self.problems_after_change("high", self.human(f"confirmed, {self.REASON}.")), [])

    def test_owned_changed_high_risk_text_block_message(self):
        blocks = [{"type": "text", "text": f"ok {self.REASON}"}]
        self.assertEqual(self.problems_after_change("high", self.human(blocks)), [])

    def test_owned_changed_medium_risk_is_only_shown(self):
        self.assertEqual(self.problems_after_change("medium"), [])


class TestReach(Case):
    def fault(self, example=CMD):
        self.logged(example=example)
        a = self.entry()
        self.assertEqual(a["status"], "failing", a)
        return a["program_fault"]

    def test_owned_reach_after_a_commit(self):
        self.prog(f"# {OWNED}\n" + GOOD)
        self.logged()
        subprocess.run(["git", "add", "prog.py"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "prog"], cwd=self.root, check=True)
        self.assertIn("prog.py:1 names the owned cases", self.entry()["program_fault"])

    def test_owned_reach_code_that_names_the_folder(self):
        self.prog(f"# {OWNED}\n" + GOOD)
        self.assertIn("prog.py:1 names the owned cases", self.fault())

    def test_owned_reach_code_that_names_a_case_file(self):
        (self.root / "old.py").write_text("a = 1\nb = 'hand.out'\n")
        self.assertIn("old.py:2 names the owned cases", self.fault())

    def test_owned_reach_docs_binary_and_old_lines_do_not_count(self):
        for name in ("notes.md", "notes.rst", "notes.txt"):
            (self.root / name).write_text(f"{OWNED} hand.out\n")
        (self.root / "blob.bin").write_bytes(b"\x00\x01 hand.out " + OWNED.encode())
        self.frozen()

    def test_owned_reach_lines_from_before_the_start_do_not_count(self):
        (self.root / ".herd/active").unlink()
        shutil.rmtree(self.dir)
        self.prog("x = 'hand.out'\n", "before.py")
        self.start()
        self.case("hand", "a 1\n", "A 1\n")
        self.frozen()

    def test_owned_reach_example_command_naming_owned(self):
        self.assertIn("names the owned cases", self.fault(example=f"python3 prog.py {{in}} {CASES}/hand.out"))

    def test_owned_reach_not_for_unmarked_tasks(self):
        start = json.loads((self.dir / "start.json").read_text())
        del start["owned"]
        (self.dir / "start.json").write_text(json.dumps(start))
        self.prog(f"# {OWNED} hand.out\n" + GOOD)
        self.frozen()


class TestRequired(Case):
    def refusals(self, risk, marked=True, cases=None):
        start = json.loads((self.dir / "start.json").read_text())
        start["risk"] = risk
        if not marked:
            del start["owned"]
        (self.dir / "start.json").write_text(json.dumps(start))
        if cases:
            self.logged(cases=cases)
        else:
            self.logged(cases=None, example="echo A 1 | cat", extra=("--expect", "A 1"))
        ev = self.verify()
        ev["risk"]["effective"] = risk
        return [p for p in herd.attack_problems(self.root, "t1", ev) if "other-reading" in p or "logged after" in p]

    def test_owned_required_at_medium_and_high(self):
        for risk in ("medium", "high"):
            self.assertIn("--cases", " ".join(self.refusals(risk)), risk)

    def test_owned_required_low_passes_with_expect(self):
        self.assertEqual(self.refusals("low"), [])

    def test_owned_required_old_task_keeps_todays_rule(self):
        self.assertEqual(self.refusals("medium", marked=False), [])

    def test_owned_required_cases_satisfy_it(self):
        self.assertEqual(self.refusals("high", cases=CASES), [])

    def test_owned_required_folder_with_no_case(self):
        self.logged()
        self.verify()
        for f in (self.root / CASES).iterdir():
            f.unlink()
        ev = self.verify()
        self.assertEqual(self.entry(ev)["status"], "failing")
        self.assertTrue(herd.attack_problems(self.root, "t1", ev))

    def test_owned_required_low_without_expect_or_cases_still_refused(self):
        ev = {"route": "standard", "risk": {"effective": "low"},
              "attacks": [{"attack": "other-reading", "status": "passing", "check": OK, "text": "t", "example": "p"}]}
        self.assertIn("--expect", " ".join(herd.missing_programs(ev)))


class TestOwnedDocs(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text()

    def test_owned_docs(self):
        text = self.read("plugin/skills/run/adversarial.md")
        for want in ("--cases", "{in}", "owned/cases", "--owned-changed", "before any code"):
            self.assertIn(want, text)
        agent = self.read("plugin/agents/herd-designer.md")
        step = next(line for line in agent.splitlines() if line.startswith("4. "))
        self.assertIn("owned/cases", step)
        self.assertLess(step.index("owned/cases"), step.index("six standard attacks"))
        run = self.read("plugin/skills/run/SKILL.md")
        self.assertIn("--cases", next(line for line in run.splitlines() if line.startswith("3. **Break it**")))

    def test_owned_docs_user_docs_and_version(self):
        for name in ("README.md", "docs/how-it-works.md"):
            for want in ("--cases", "--owned-changed"):
                self.assertIn(want, self.read(name), name)
        entries = self.read("CHANGELOG.md").split("\n## ")  # by version: later releases go on top
        entry = next(e for e in entries if e.startswith("0.15.0\n"))
        for want in ("0.15.0", "#190", "--cases"):
            self.assertIn(want, entry)

    def test_owned_docs_usage_names_the_flags(self):
        for want in ("--cases", "--owned-changed"):
            self.assertIn(want, herd.USAGE["note"])


class TestBadOwned(Case):
    """What goes wrong after a good note ends in one message, never a traceback or a skipped case."""

    def broken(self, damage):
        self.case("zz", "d\n", "D\n")
        self.logged()
        damage()
        if (self.root / CASES).is_dir():  # the damage is what this test checks, not the second look before red
            self.second_look()
        p = run_herd(self.root, "verify")
        self.assertNotIn("Traceback", p.stdout + p.stderr)
        self.assertEqual(self.entry()["status"], "failing")

    def test_bad_owned_missing_out_is_not_skipped(self):
        self.broken(lambda: (self.root / CASES / "zz.out").unlink())

    def test_bad_owned_non_utf8_out(self):
        self.broken(lambda: (self.root / CASES / "zz.out").write_bytes(b"\xff\n"))

    def test_bad_owned_folder_removed(self):
        self.broken(lambda: shutil.rmtree(self.root / OWNED))

    def test_bad_owned_unreadable_owned_json(self):
        self.frozen()
        (self.dir / "owned.json").write_text("{not json")
        p = run_herd(self.root, "verify")
        self.assertNotIn("Traceback", p.stdout + p.stderr)
        self.assertIn("owned.json", self.verify()["red_unreadable"])

    def test_bad_owned_cases_is_a_file(self):
        p = self.note(cases=CASES + "/hand.in")
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("Traceback", p.stderr)

    def test_collision_cases_with_the_same_input_each_count(self):
        self.case("twin", "a 1\nb 2\nc 3\n", "something else\n")
        self.logged()
        self.assertTrue(self.entry()["example_fault"].startswith("case twin: "))


class TestGenerated(Case):
    """The verdict and the numbers in the fault, recomputed here by other code on random outputs."""

    @staticmethod
    def lines(text):
        rows = [r.strip() for r in text.replace("\r\n", "\n").split("\n")]
        while rows and rows[-1] == "":
            rows.pop()
        return rows

    def oracle(self, want, got):
        if not got.strip():
            return "case hand: printed nothing on stdout"
        a, b = self.lines(want), self.lines(got)
        if a == b:
            return None
        k = 0
        while k < min(len(a), len(b)) and a[k] == b[k]:
            k += 1
        x, y = (a + [""] * len(b))[k], (b + [""] * len(a))[k]
        return (f"case hand: expected {len(a)} lines, got {len(b)}; "
                f"first difference at line {k + 1}: expected '{x}', got '{y}'")

    def test_generated_compare_matches_separate_code(self):
        rng = random.Random(190)
        parts = ("a", "B", " ", "\n", "\n", "\r\n", "7")
        text = lambda: "".join(rng.choices(parts, k=rng.randrange(9)))
        self.logged()
        for i in range(24):
            want = text() + "z\n"
            got = (want, want.replace("\r\n", "\n").replace("\n", "\r\n") + "\n\n", text(), want + text())[i % 4]
            with self.subTest(want=want, got=got):
                (self.root / CASES / "hand.out").write_bytes(want.encode())
                self.prog(f"import sys\nsys.stdout.buffer.write({got.encode()!r})\n")
                a = herd.run_attacks(self.root, herd.load_notes(self.root, "t1"), {})[-1]
                self.assertEqual(a.get("example_fault"), self.oracle(want, got))


class TestReadings(Case):
    def test_readings_of_in_and_cases(self):
        for example, cases in (("python3 prog.py {in}", CASES), ("python3 prog.py {in} {in}", CASES + "/"),
                               ("python3 -c \"import sys; exec(open('prog.py').read())\" {in}", "ABSOLUTE")):
            with self.subTest(example=example):
                shutil.rmtree(self.dir)
                (self.root / ".herd/active").unlink()
                self.start()
                self.case("hand", "a 1\n", "A 1\n")
                self.logged(example=example, cases=str(self.root / CASES) if cases == "ABSOLUTE" else cases)
                self.assertEqual(self.entry()["status"], "passing")

    def test_readings_in_as_stdin(self):
        self.prog("import sys\nfor line in sys.stdin:\n    print(line.rstrip().upper())\n")
        self.logged(example="python3 prog.py < {in}")
        self.assertEqual(self.entry()["status"], "passing")


def demo(mode):
    """One case in a temporary project: the exit code of the herd note, or the fault of a coarser output."""
    case = TestCases("test_cases_exact_match_passes")
    TestCases.setUpClass()
    case.setUp()
    try:
        if mode == "example":
            case.prog(prints("A 1 B 2 C 3\n"))
            case.logged()
            print(case.entry().get("example_fault"))
            return 0
        if mode == "broken":
            case.case("lonely", "a\n", None)
        p = case.note(extra=("--expect", "A 1") if mode == "contradictory" else ())
        sys.stderr.write(p.stderr)
        # only the intended refusal counts: an unknown flag also exits 1
        return p.returncode if "unknown flag" not in p.stderr else 0
    finally:
        case.tearDown()
        case.doCleanups()
        TestCases.tearDownClass()


if __name__ == "__main__":
    if sys.argv[1:2] and sys.argv[1] in ("contradictory", "broken", "example"):
        sys.exit(demo(sys.argv[1]))
    unittest.main()
