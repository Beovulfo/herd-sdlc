"""The Stop gate: tests for what the mutation run of issue #157 found no test would catch (`python3 tests/mutate.py
gate`). Each names the mutant kind it kills."""
import json
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import Base, git

RUN = ("<command-message>herd:run</command-message>\n<command-name>/herd:run</command-name>\n"
       "<command-args>Fix the typo in README.md</command-args>")
EDIT = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "name": "Edit", "input": {"file_path": "README.md", "old_string": "x", "new_string": "y"}}]}}
INIT = {"type": "assistant", "message": {"content": [
    {"type": "tool_use", "name": "Bash", "input": {"command": "python3 /p/scripts/herd.py init t1 \"g\""}}]}}


class GateCase(Base):
    def run_log(self, *lines):
        """A session log: a /herd:run request, then the given lines (dicts as JSON, bytes as they are)."""
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        os.close(fd)
        path = Path(path)
        self.addCleanup(path.unlink, missing_ok=True)
        rows = [{"type": "user", "message": {"role": "user", "content": RUN}}, *lines]
        path.write_bytes(b"".join(r if isinstance(r, bytes) else json.dumps(r).encode() + b"\n" for r in rows))
        return path

    def stop(self, log, root=None):
        return herd.gate(root or self.root, {"transcript_path": str(log)})

    def passing(self):
        self.task(attacks=True)
        (self.root / "greet.txt").write_text("hello")


class TestNoInitGate(GateCase):
    def reason(self, n):
        return (f"This session was started with /herd:run and edited files, but no Herd task was started "
                f"({n}/{herd.MAX_BLOCKS} stop attempts blocked). Run `python3 {herd.SELF} init <slug> \"<goal>\"` "
                "and follow the run skill, even for a docs-only change. If the human dropped the task, say so and stop.")

    def record(self):
        return self.root / ".git" / herd.NOINIT_FILE

    def test_exact_reason_and_a_dated_record(self):  # message text, `now`, the "at" key
        log = self.run_log(EDIT)
        self.assertEqual(self.stop(log), {"decision": "block", "reason": self.reason(1)})
        entry = json.loads(self.record().read_text())[os.path.realpath(log)]
        self.assertEqual(entry["blocks"], 1)
        self.assertIsNotNone(datetime.fromisoformat(entry["at"]).tzinfo)

    def test_a_hand_edited_record_counts_from_zero(self):  # the defaults when "blocks" is missing or not a number
        log = self.run_log(EDIT)
        for entry in ({}, {"blocks": "x"}, {"blocks": None}):
            with self.subTest(entry=entry):
                self.record().write_text(json.dumps({os.path.realpath(log): entry}))
                self.assertEqual(self.stop(log)["reason"], self.reason(1))

    def test_outside_git_every_session_stops(self):  # `not record` must allow on its own
        with tempfile.TemporaryDirectory() as plain:
            self.assertIsNone(self.stop(self.run_log(EDIT), root=plain))

    def test_a_bad_line_before_herd_init_is_skipped_not_the_rest(self):  # continue, not break
        self.assertIsNone(self.stop(self.run_log(EDIT, b"{not json\n", INIT)))

    def test_content_that_is_not_a_list(self):  # null content is no tool use, not a crash
        log = self.run_log({"type": "assistant", "message": {"content": None}}, EDIT)
        self.assertEqual(self.stop(log)["decision"], "block")

    def test_a_log_with_bytes_that_are_not_utf8_is_read(self):  # errors="replace"
        self.assertEqual(self.stop(self.run_log(b"\xff\xfe broken\n", EDIT))["decision"], "block")

    def test_an_unreadable_start_json_is_no_owner(self):  # _state(start, {}): a broken task file never crashes
        start = self.root / ".herd" / "tasks" / "old" / "start.json"
        start.parent.mkdir(parents=True)
        start.write_text("{")
        self.assertEqual(self.stop(self.run_log(EDIT))["decision"], "block")

    def test_an_unreadable_subagent_log_lets_the_session_stop(self):  # the except returns False
        log = self.run_log(EDIT)
        sub = log.parent / log.stem / "subagents" / "agent-1.jsonl"
        sub.mkdir(parents=True)  # a folder where a log should be: reading it is an OSError
        self.addCleanup(shutil.rmtree, log.parent / log.stem)
        self.assertIsNone(self.stop(log))


class TestTaskGate(GateCase):
    def done_reason(self, commit=""):
        return (f"Herd task `t1`: the evidence passes (1/{herd.MAX_BLOCKS}).{commit} Run `python3 {herd.SELF} done` "
                "to close the task and print the final report, then paste it.")

    COMMIT = (" Commit first: pull requests are on, so `herd done` refuses uncommitted work; if you may not commit, "
              "say so and stop.")

    def test_passing_without_pull_requests_asks_only_for_herd_done(self):
        self.passing()
        herd.verify(self.root, "t1")
        self.assertEqual(self.stop(self.root / "s.jsonl")["reason"], self.done_reason())

    def test_pull_requests_on_and_work_committed_needs_no_commit(self):  # both conditions, and only the work
        (self.root / "herd.toml").write_text("[pr]\nopen = true\n")
        self.passing()
        git(self.root, "add", "herd.toml", "greet.txt")
        git(self.root, "commit", "-q", "-m", "work")  # .herd/ stays untracked: Herd's own state, not the work
        herd.verify(self.root, "t1")
        self.assertEqual(self.stop(self.root / "s.jsonl")["reason"], self.done_reason())

    def test_a_task_with_a_pull_request_needs_a_commit(self):  # the task's `pr` file counts without [pr] open
        self.passing()
        (self.root / ".herd/tasks/t1/pr").write_text("https://example.com/pr/1\n")
        herd.verify(self.root, "t1")
        self.assertEqual(self.stop(self.root / "s.jsonl")["reason"], self.done_reason(self.COMMIT))

    def test_not_done_reason_is_exact(self):
        self.task()
        self.assertEqual(self.stop(self.root / "s.jsonl")["reason"], (
            f"Herd task `t1` is not done (1/{herd.MAX_BLOCKS} stop attempts blocked). no evidence yet: run "
            f"`herd verify`. Run `python3 {herd.SELF} verify` after fixing. If you are stuck, ask the human one "
            f"question and stop. If the human abandoned the task, run `python3 {herd.SELF} cancel --reason \"...\"`."))

    def test_problems_are_joined_with_semicolons(self):
        self.task()
        herd.verify(self.root, "t1")
        self.assertIn(f"C1 is failing: {herd.load_task(self.root, 't1')['criteria'][0]['text']}; ",
                      self.stop(self.root / "s.jsonl")["reason"])

    def test_a_hand_edited_counter_counts_from_zero(self):  # _count: not a number is 0, not 1
        self.task()
        (self.root / ".herd/tasks/t1/gate_blocks").write_text("x")
        self.assertIn(f"(1/{herd.MAX_BLOCKS} stop attempts blocked)", self.stop(self.root / "s.jsonl")["reason"])


class TestOwner(GateCase):
    def test_a_reopening_session_is_an_owner(self):  # `==` or `_owned_by`, not and
        self.task()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(os.path.realpath(tmp.name))
        for name in ("a.jsonl", "b.jsonl"):
            (home / name).touch()
        path = self.root / ".herd/tasks/t1/start.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "session": str(home / "a.jsonl"),
                                    "sessions": [str(home / "b.jsonl")]}))
        self.assertEqual(self.stop(home / "b.jsonl")["decision"], "block")

    def test_a_bad_session_entry_does_not_hide_the_next(self):  # continue, not break
        self.assertTrue(herd._owned_by({"session": "a\0b", "sessions": ["/x/log.jsonl"]}, "/x/log.jsonl"))
