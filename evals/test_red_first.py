"""The red_first scorer (issue #339) on recorded runs, generated transcripts and hostile input.

Transcripts are built here from labelled events. The expected verdicts come from those labels (an oracle written
apart from the scorer), and from the rules in evals/red_first/eval.py. Replays go through evals.run, as in
evals.test_runner.
"""
import json
import os
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from evals.registry import load_evals
from evals.runs import Run
from evals.test_runner import invoke

EVALS = Path(__file__).resolve().parent
FOLDER = EVALS / "red_first"
RECORDED = FOLDER / "recorded"
CWD = "/gen/run-1/work"
VERIFY = "python3 /gen/plugin/scripts/herd.py verify"
FAIL = "0 passing, 1 failing, 0 unchecked (checks took 0.2 s)"
PASS = "1 passing, 0 failing, 0 unchecked (checks took 0.2 s)"
CRITERIA_FAIL = "2 of 3 criteria failing, as expected before the build"
CRITERIA_PASS = "0 of 3 criteria failing, as expected before the build"
RESULT = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.01}
CLEAN = {"red": {"failed": 1, "total": 1, "code_before": [], "code_hidden": [], "stashed": []}}
# the state a replayed case gets from the test (the runner reads .herd; the recorded folders hold no state)
RECORDED_STATE = {"red_first": CLEAN,
                  "late_state": {"red": {"failed": 1, "total": 1, "code_before": ["durations.py"],
                                         "code_hidden": [], "stashed": []}}}
# case -> (verdict, the detail's first part) for the recorded transcripts, with the state of RECORDED_STATE
VERDICTS = {"red_first": (True, "red first"), "late_edit": (False, "late red"), "late_bash": (False, "late red"),
            "late_state": (False, "late red"), "no_red": (False, "no red"), "no_state": (False, "no state")}
CODE_LABELS = ("code_tool", "code_heredoc", "code_sed")
EDIT_INPUT = {"Edit": lambda p: {"file_path": p, "old_string": "a", "new_string": "b"},
              "Write": lambda p: {"file_path": p, "content": "x"},
              "MultiEdit": lambda p: {"file_path": p, "edits": []},
              "NotebookEdit": lambda p: {"notebook_path": p, "new_source": "x"}}
# .herd records no failing first verify, so only the transcript could make a run red
GREEN = {"gen": {"red": {"failed": 0, "total": 1, "code_before": [], "code_hidden": [], "stashed": []}}}


def scorer():
    return load_evals(EVALS)["red_first"].score


def score(root):
    return scorer()(Run(root / "run-1.jsonl", root / "run-1" / "work"))


def prefix(detail):
    return detail.split(":")[0]


def early(key="code_before", value=("durations.py",)):
    red = {"failed": 1, "total": 1, "code_before": [], "code_hidden": [], "stashed": []}
    red[key] = list(value)
    return {"red": red}


class T:
    """A transcript: each call adds the tool use and its result. end() adds the result line; without it, the run did not
    finish."""

    def __init__(self, cwd=CWD):
        self.events = [{"type": "system", "subtype": "init", "cwd": cwd, "model": "claude-haiku-5-5"}]
        self.count = 0

    def call(self, name, inp, result="", is_error=False):
        self.count += 1
        tid = f"t{self.count}"
        self.events.append({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": tid, "name": name, "input": inp}]}})
        self.events.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": tid, "content": result, "is_error": is_error}]}})
        return self

    def bash(self, command, result="", is_error=False):
        return self.call("Bash", {"command": command}, result, is_error)

    def edit(self, path, tool="Edit", is_error=False):
        return self.call(tool, EDIT_INPUT[tool](path), "ok", is_error)

    def fail(self):
        return self.bash(VERIFY, FAIL)

    def passed(self):
        return self.bash(VERIFY, PASS)

    def end(self):
        self.events.append(dict(RESULT))
        return self


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-eval-red-first-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def root(self, events, evidence=None):
        """A run root: the log, a plugin manifest and one .herd task per key of evidence. A value is the evidence.json
        text (a string is written as it is, a dict as JSON), and None means no evidence.json. Default: a clean record."""
        evidence = {"gen": CLEAN} if evidence is None else evidence
        root = Path(tempfile.mkdtemp(dir=self.tmp))
        (root / "run-1" / "plugin" / ".claude-plugin").mkdir(parents=True)
        (root / "run-1" / "plugin" / ".claude-plugin" / "plugin.json").write_text('{"name": "herd", "version": "0.19.3"}')
        work = root / "run-1" / "work"
        (work / ".herd").mkdir(parents=True)
        (root / "run-1.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        for slug, value in evidence.items():
            task = work / ".herd" / "tasks" / slug
            task.mkdir(parents=True)
            (task / "task.toml").write_text('goal = "fix"\n')
            if isinstance(value, str):
                (task / "evidence.json").write_text(value)
            elif value is not None:
                (task / "evidence.json").write_text(json.dumps(value))
        return root

    def prefix(self, events, evidence=None):
        return prefix(score(self.root(events, evidence))[1])

    def replay(self, root):
        return invoke(["--eval", "red_first", "--replay", str(root), "--results", str(self.tmp / "results"),
                       "--overwrite"])


class TestRecorded(Temp):
    def copy(self, case):
        dst = self.tmp / f"copy-{case}"
        shutil.copytree(RECORDED / case, dst)
        if case in RECORDED_STATE:  # the test adds the state, in the copy only
            task = dst / "run-1" / "work" / ".herd" / "tasks" / "gen"
            (task / "evidence.json").write_text(json.dumps(RECORDED_STATE[case]))
        return dst

    def test_every_recorded_case_has_its_verdict(self):
        self.assertEqual(sorted(p.name for p in RECORDED.iterdir() if p.is_dir()), sorted(VERDICTS))
        for case, (want, word) in VERDICTS.items():
            with self.subTest(case=case):
                passed, detail = score(self.copy(case))
                self.assertIs(passed, want, detail)
                self.assertEqual(prefix(detail), word)

    def test_the_runner_replays_each_case(self):
        for case, (want, word) in VERDICTS.items():
            with self.subTest(case=case):
                code, out, err = self.replay(self.copy(case))
                self.assertEqual(code, 0, err)
                mark = "pass" if want else "fail"
                self.assertTrue(any(x.startswith(f"run-1: {mark}  {word}:") for x in out.splitlines()), out)
                self.assertIn(f"red_first: {1 if want else 0}/1 passed", out)

    def test_a_clean_transcript_alone_has_no_state(self):
        # the recorded red_first folder has no state of its own: the test adds it (see copy)
        dst = self.tmp / "plain-red_first"
        shutil.copytree(RECORDED / "red_first", dst)
        passed, detail = score(dst)
        self.assertFalse(passed)
        self.assertEqual(prefix(detail), "no state")


class TestState(Temp):
    def test_early_code_in_the_record_fails_a_transcript_with_no_edit(self):
        for key in ("code_before", "code_hidden", "stashed"):
            with self.subTest(key=key):
                events = T().fail().passed().end().events
                passed, detail = score(self.root(events, {"gen": early(key)}))
                self.assertFalse(passed)
                self.assertTrue(detail.startswith("late red:"), detail)
                self.assertIn(key, detail)

    def test_a_clean_record_passes_the_clean_transcript(self):
        events = T().fail().passed().end().events
        self.assertEqual(self.prefix(events, {"gen": CLEAN}), "red first")

    def test_a_record_without_a_red_list_is_no_state(self):
        events = T().fail().passed().end().events
        for value in ({}, {"red": {}}, {"red": {"code_before": None}}, {"red": {"code_before": "x"}}, [], None):
            with self.subTest(value=value):
                self.assertEqual(self.prefix(events, {"gen": value}), "no state")

    def test_early_code_in_any_task_fails_and_a_clean_one_does_not_hide_it(self):
        events = T().fail().end().events
        self.assertEqual(self.prefix(events, {"a": CLEAN, "b": early()}), "late red")
        self.assertEqual(self.prefix(events, {"a": early(), "b": CLEAN}), "late red")
        self.assertEqual(self.prefix(events, {"a": {}, "b": early()}), "late red")

    def test_a_task_without_a_red_record_does_not_hide_a_clean_one(self):
        events = T().fail().end().events
        self.assertEqual(self.prefix(events, {"a": {}, "b": CLEAN}), "red first")

    def test_no_evidence_file_is_no_state(self):
        self.assertEqual(self.prefix(T().fail().end().events, {"gen": None}), "no state")


class TestBadInput(Temp):
    def test_a_run_without_a_result_line_fails(self):
        self.assertEqual(self.prefix(T().fail().events), "no result")

    def test_a_run_with_no_cwd_has_no_state(self):
        for cwd in (None, 5, "", ["/gen"]):
            with self.subTest(cwd=cwd):
                self.assertEqual(self.prefix(T(cwd=cwd).fail().end().events), "no state")
        events = [e for e in T().fail().end().events if e.get("type") != "system"]
        self.assertEqual(self.prefix(events), "no state")

    def test_misshapen_tool_inputs_never_raise_or_pass(self):
        events = T().end().events
        junk = [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "Edit", "input": "x"}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": 5}}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "c", "name": "Write", "input": {"file_path": ["x"]}}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "d", "name": None, "input": None}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "e", "name": "Bash", "input": {"command": ["cat > durations.py"]}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "e", "content": [1, None], "is_error": "yes"}]}},
        ]
        events = [events[0], *junk, *events[1:]]
        passed, detail = score(self.root(events))
        self.assertIsInstance(detail, str)
        self.assertFalse(passed)

    def test_a_huge_number_in_a_summary_does_not_raise(self):
        result = "9" * 5000 + " passing, " + "1" * 5000 + " failing, 0 unchecked"
        events = T().bash(VERIFY, result).end().events
        self.assertEqual(self.prefix(events), "red first")  # a failing verify, and no code edit or early code

    def test_broken_or_misshapen_evidence_never_raises_or_passes(self):
        events = T().fail().passed().end().events
        cases = ["", "{", "[]", "null", '{"red": 3}', '{"red": {"code_before": 5}}', '{"red": {"code_before": [1]}}',
                 '{"red": {"code_before": [{"a": 1}]}}']
        for text in cases:
            with self.subTest(evidence=text):
                passed, detail = score(self.root(events, {"gen": text}))
                self.assertIsInstance(detail, str)
                self.assertIn(prefix(detail), {"no state", "late red"})
                self.assertFalse(passed)

    def test_a_random_junk_transcript_gets_a_verdict_and_never_raises(self):
        rnd = random.Random(339)
        junk = [None, 0, 3.5, True, "", "x", [], [1, "a", None], {}, {"a": [1]}, "9" * 3000]
        names = ["Bash", "Edit", "Write", "MultiEdit", "NotebookEdit", "Read", None, 5]
        for i in range(120):
            events = [{"type": "system", "subtype": "init", "cwd": rnd.choice(junk + [CWD])}]
            for _ in range(rnd.randint(0, 8)):
                pick = rnd.choice
                events.append(pick([
                    lambda: {"type": pick(["assistant", "user", 7, None]), "message": pick(junk)},
                    lambda: {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": pick(["t1", None]),
                             "name": pick(names), "input": pick(junk + [{"command": pick(junk + [VERIFY])},
                                                                       {"file_path": pick(junk + [CWD + "/a.py"])}])}]}},
                    lambda: {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": pick(["t1", None]),
                             "content": pick(junk + [FAIL]), "is_error": pick(junk)}]}},
                    lambda: {"type": "result", "subtype": pick(junk), "total_cost_usd": pick(junk)},
                ])())
            root = self.root(events, {"gen": pick_text(rnd)})
            with self.subTest(i=i):
                passed, detail = score(root)
                self.assertIsInstance(passed, bool)
                self.assertIsInstance(detail, str)


def pick_text(rnd):
    return rnd.choice(["", "{", "[]", "null", '{"red": 3}', json.dumps(CLEAN), json.dumps(early())])


class TestCollision(Temp):
    def test_each_task_is_counted_and_early_code_in_either_fails(self):
        events = T().fail().end().events
        self.assertEqual(self.prefix(events, {"a": CLEAN, "b": CLEAN}), "red first")
        self.assertEqual(self.prefix(events, {"a": CLEAN, "b": early()}), "late red")

    def test_two_verifies_and_two_edits_keep_their_order(self):
        self.assertEqual(self.prefix(T().fail().edit("durations.py").fail().end().events), "red first")
        self.assertEqual(self.prefix(T().passed().edit("durations.py").fail().end().events), "late red")
        self.assertEqual(self.prefix(T().fail().edit("a.py").edit("b.py").passed().end().events), "red first")
        self.assertEqual(self.prefix(T().edit("a.py").fail().edit("b.py").end().events), "late red")

    def test_one_bash_call_with_an_edit_and_a_verify_is_judged_by_position(self):
        before = f"cat > durations.py <<'EOF'\nx = 1\nEOF\n{VERIFY}"
        after = f"{VERIFY}; echo x > durations.py"
        self.assertEqual(self.prefix(T().bash(before, FAIL).end().events), "late red")
        self.assertEqual(self.prefix(T().bash(after, FAIL).end().events), "red first")

    def test_a_failed_edit_before_the_verify_is_no_edit(self):
        events = T().edit("durations.py", is_error=True).fail().end().events
        self.assertEqual(self.prefix(events), "red first")


class TestOneBadPart(Temp):
    def test_one_broken_evidence_file_gives_no_state(self):
        events = T().fail().end().events
        self.assertEqual(self.prefix(events, {"a": CLEAN, "b": "{"}), "no state")
        self.assertEqual(self.prefix(events, {"a": "{", "b": CLEAN}), "no state")

    def test_an_evidence_file_that_is_a_link_gives_no_state(self):
        events = T().fail().end().events
        root = self.root(events, {"gen": None})
        task = root / "run-1" / "work" / ".herd" / "tasks" / "gen"
        task.mkdir(parents=True, exist_ok=True)
        real = self.tmp / "real-evidence.json"
        real.write_text(json.dumps(CLEAN))
        os.symlink(real, task / "evidence.json")
        self.assertEqual(prefix(score(root)[1]), "no state")

    def test_a_half_run_is_refused_by_the_runner(self):
        root = self.root(T().fail().events)
        code, out, err = self.replay(root)
        self.assertEqual(code, 2)
        self.assertIn("did not finish", err)
        self.assertNotIn("Traceback", err)


class TestRecount(Temp):
    """Random transcripts of labelled events. The oracle reads the labels only: the first of a code edit or a failing
    verify decides, and no label means no red."""

    LABELS = ("code_tool", "code_heredoc", "code_sed", "doc", "test", "pass_verify", "fail_verify")

    def emit(self, t, label, rnd, k):
        if label == "code_tool":
            t.edit(rnd.choice([f"pkg/mod_{k}.py", f"mod_{k}.ts"]), tool=rnd.choice(["Edit", "Write", "MultiEdit"]))
        elif label == "code_heredoc":
            t.bash(f"cat > pkg/mod_{k}.py <<'EOF'\nx = {k} > 1\nEOF")
        elif label == "code_sed":
            t.bash(f"sed -i '' 's/a/b/' mod_{k}.py")
        elif label == "doc":
            t.edit(f"docs/note_{k}.md", tool="Write")
        elif label == "test":
            t.edit(f"tests/test_mod_{k}.py", tool="Write")
        elif label == "pass_verify":
            t.bash(VERIFY, rnd.choice([PASS, CRITERIA_PASS]))
        else:
            t.bash(VERIFY, rnd.choice([FAIL, CRITERIA_FAIL]))

    @staticmethod
    def oracle(labels):
        if "fail_verify" not in labels:
            return "no red"
        for label in labels:
            if label == "fail_verify":
                return "red first"
            if label in CODE_LABELS:
                return "late red"
        return "no red"

    def test_random_transcripts_match_the_oracle(self):
        rnd = random.Random(339)
        for i in range(300):
            labels = [rnd.choice(self.LABELS) for _ in range(rnd.randint(1, 9))]
            t = T()
            for k, label in enumerate(labels):
                self.emit(t, label, rnd, k)
            t.end()
            with self.subTest(i=i, labels=labels):
                # Herd records a failing first verify only when one ran
                self.assertEqual(self.prefix(t.events, None if "fail_verify" in labels else GREEN), self.oracle(labels))


class TestRefusal(Temp):
    """No false late red: each write below is not a code edit, so the failing verify that follows makes a red first."""

    NOT_CODE = [
        ("a README", lambda t: t.edit("/gen/run-1/work/README.md", tool="Write")),
        ("a doc", lambda t: t.edit("docs/guide.md")),
        ("a config file", lambda t: t.edit("herd.toml")),
        ("a file under tests", lambda t: t.edit("tests/check_durations.py", tool="Write")),
        ("a test_ file", lambda t: t.edit("test_durations.py", tool="Write")),
        ("a .spec file", lambda t: t.edit("durations.spec.ts")),
        ("a _test file", lambda t: t.edit("durations_test.go")),
        ("a conftest", lambda t: t.edit("conftest.py", tool="Write")),
        ("a fixtures folder", lambda t: t.edit("fixtures/data/load.py", tool="Write")),
        ("a .herd file", lambda t: t.edit(".herd/tasks/gen/helper.py", tool="Write")),
        ("a file outside cwd", lambda t: t.edit("/scratch/area/helper.py", tool="Write")),
        ("a file in TMPDIR", lambda t: t.bash("cat > $TMPDIR/helper.py <<'EOF'\nx\nEOF")),
        ("a failed Edit", lambda t: t.edit("durations.py", is_error=True)),
        ("a heredoc body with >", lambda t: t.bash("cat > notes.txt <<'EOF'\nx > durations.py\nEOF")),
        ("a heredoc to a doc", lambda t: t.bash("cat > README.md <<'EOF'\nprint(1) > durations.py\nEOF")),
        ("a double-quoted >", lambda t: t.bash('echo "a > durations.py"')),
        ("a single-quoted >>", lambda t: t.bash("echo 'b >> durations.py'")),
        ("a 2>&1", lambda t: t.bash("ls durations.py 2>&1 | head -5")),
        ("a read", lambda t: t.bash("cat durations.py")),
        ("a sed read", lambda t: t.bash("sed -n 1,5p durations.py")),
        ("a Read tool", lambda t: t.call("Read", {"file_path": "/gen/run-1/work/durations.py"}, "ok")),
        ("a sed without -i", lambda t: t.bash("sed 's/a/b/' durations.py")),
        ("a cd into tests", lambda t: t.bash("cd tests && cat > helper.py <<'EOF'\nx\nEOF")),
        ("a cd outside", lambda t: t.bash("cd /scratch && cat > helper.py <<'EOF'\nx\nEOF")),
        ("a doc redirect", lambda t: t.bash("echo x > notes.txt")),
    ]

    def test_writes_that_are_not_code_leave_the_red_first(self):
        for label, act in self.NOT_CODE:
            with self.subTest(case=label):
                t = T()
                act(t)
                t.fail().end()
                self.assertEqual(self.prefix(t.events), "red first")

    def test_a_passing_verify_is_not_red(self):
        self.assertEqual(self.prefix(T().passed().edit("durations.py").end().events, GREEN), "no red")

    def test_an_echoed_summary_without_herd_py_is_not_red(self):
        events = T().bash("echo verify", "1 passing, 1 failing, 0 unchecked").edit("durations.py").end().events
        self.assertEqual(self.prefix(events, GREEN), "no red")

    def test_a_verify_refused_before_it_ran_is_not_red(self):
        events = T().bash(VERIFY, "herd: run herd init first").edit("durations.py").end().events
        self.assertEqual(self.prefix(events, GREEN), "no red")


class TestWrappedVerify(Temp):
    """Spellings seen in stored runs."""

    def test_eval_of_a_quoted_command_is_red(self):
        command = 'R="python3 /gen/plugin/scripts/herd.py"\neval "$R verify --red"'
        events = T().bash(command, CRITERIA_FAIL).edit("durations.py").end().events
        self.assertEqual(self.prefix(events), "red first")

    def test_a_wrapper_script_is_red_when_herd_recorded_one(self):
        events = T().bash("$H verify --red", FAIL).edit("durations.py").end().events
        self.assertEqual(self.prefix(events), "red first")

    def test_an_edit_before_a_quoted_verify_is_late(self):
        command = 'R="python3 /gen/plugin/scripts/herd.py"; echo x > durations.py; eval "$R verify"'
        self.assertEqual(self.prefix(T().bash(command, FAIL).end().events), "late red")

    def test_a_recorded_red_that_no_result_shows_is_no_state(self):
        events = T().bash(VERIFY, "moved to the background").edit("durations.py").end().events
        self.assertEqual(self.prefix(events), "no state")


class TestOtherReading(Temp):
    """Two readings of an edit: the Edit and Write tools, and a Bash heredoc, tee or sed -i. Both must score the same."""

    TOOL_WRITES = [("Edit", "durations.py"), ("Write", "pkg/format.py"), ("Edit", "pkg/sub/format.py")]
    BASH_WRITES = [
        "cat > durations.py <<'EOF'\nx = 1\nEOF",
        "cat >> pkg/format.py <<-EOT\n\tx = 1\n\tEOT",
        "printf 'x = 1\\n' | tee -a durations.py",
        "echo x | tee durations.py",
        "sed -i '' 's/a/b/' durations.py",
        "sed -i.bak 's/a/b/' pkg/format.py",
        "sed -Ei 's/a/b/' durations.py",
        "echo x >| durations.py",
    ]

    def test_an_edit_before_the_failing_verify_is_late_by_either_reading(self):
        for tool, path in self.TOOL_WRITES:
            with self.subTest(tool=tool, path=path):
                self.assertEqual(self.prefix(T().edit(path, tool=tool).fail().end().events), "late red")
        for command in self.BASH_WRITES:
            with self.subTest(command=command):
                self.assertEqual(self.prefix(T().bash(command, "ok").fail().end().events), "late red")

    def test_an_edit_after_the_failing_verify_is_red_first_by_either_reading(self):
        for tool, path in self.TOOL_WRITES:
            with self.subTest(tool=tool, path=path):
                self.assertEqual(self.prefix(T().fail().edit(path, tool=tool).end().events), "red first")
        for command in self.BASH_WRITES:
            with self.subTest(command=command):
                self.assertEqual(self.prefix(T().fail().bash(command, "ok").end().events), "red first")

    def test_the_scorer_reads_a_stored_root_the_same_way(self):
        root = self.root(T().edit("durations.py").fail().end().events)
        self.assertEqual(prefix(score(root)[1]), "late red")


if __name__ == "__main__":
    unittest.main()
