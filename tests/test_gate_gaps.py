"""Gate gaps closed in deterministic code: a slow regression baseline no longer holds `herd init` (`herd done` takes
it from the start commit), the agent cannot edit a frozen human criterion's check, and
`herd pr` marks the draft it made for red CI ready once the checks are green."""
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd, herd_regression as r
from tests.test_pr_flags import URL
from tests.test_pr_ready_gate import GREEN, PENDING, RED, Gate, checks_json

REPORT = "<testsuite><testcase classname='a' name='b'/></testsuite>"
FAIL = "<testsuite><testcase classname='a' name='b'><failure/></testcase></testsuite>"


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


class TestBackgroundBaseline(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            git(self.root, *cmd)
        (self.root / "ok").write_text("passed")
        cmd = (f'sleep 0.6; if grep -q passed ok; then echo "{REPORT}" > "$HERD_REGRESSION_REPORT"; exit 0; '
               f'else echo "{FAIL}" > "$HERD_REGRESSION_REPORT"; exit 1; fi')
        (self.root / "suite.sh").write_text(cmd + "\n")
        (self.root / "herd.toml").write_text('[regression]\ncommand = "sh suite.sh"\ntimeout_s = 20\n')
        (self.root / ".gitignore").write_text(".herd/\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        patch = mock.patch.object(herd, "INIT_BASELINE_S", 0.2)
        patch.start()
        self.addCleanup(patch.stop)

    def init(self):
        began = time.monotonic()
        herd.init_task(self.root, "t", "goal", quick_check="true")
        return time.monotonic() - began

    def test_init_returns_and_done_takes_the_baseline_from_the_start_snapshot(self):
        (self.root / "ok").write_text("passed ")  # an uncommitted change at init is in the start snapshot
        self.assertLess(self.init(), 0.6 + 0.3)  # not held for the whole suite
        record = herd.regression_baseline(self.root, "t")
        self.assertEqual(record["status"], "unavailable")
        self.assertIn("herd done runs it on the start commit", record["reason"])
        self.assertNotEqual(record["commit"], git(self.root, "rev-parse", "HEAD"))  # the stash snapshot
        (self.root / "ok").write_text("broken")  # the agent's change breaks the existing test
        got = herd._rebuild_baseline(self.root, "t", record, None)
        self.assertEqual((got["status"], got["tests"]), ("recorded", {"a::b": "passed"}))
        self.assertEqual(herd.regression_baseline(self.root, "t")["status"], "recorded")
        self.assertEqual(r.compare(self.root, got)[0], ["existing test regressed: a::b (failed)"])
        self.assertFalse(hasattr(r, "start_background"))  # nothing runs detached (0.24.7)

    def test_a_fast_suite_is_still_taken_at_init(self):
        with mock.patch.object(herd, "INIT_BASELINE_S", 10):
            herd.init_task(self.root, "t", "goal", quick_check="true")
        self.assertEqual(herd.regression_baseline(self.root, "t")["status"], "recorded")

    def test_a_0_24_6_background_record_is_taken_again_at_done(self):
        d = herd._dir(self.root, "t")
        d.mkdir(parents=True)
        head = git(self.root, "rev-parse", "HEAD")
        spec = {"command": "sleep 0.1; echo \"" + REPORT + "\" > \"$HERD_REGRESSION_REPORT\"", "timeout_s": 5,
                "format": "junit"}
        record = {"spec": spec, "status": "unavailable", "reason": "slow", "background": head}
        (d / "start.json").write_text(json.dumps({"head": head, "regression": record}))
        (d / "baseline.json").write_text(json.dumps({"status": "running"}))  # the child that died: never read
        self.assertEqual(herd._rebuild_baseline(self.root, "t", record, None)["status"], "recorded")


class TestFrozenHumanCheck(unittest.TestCase):
    TOML = 'goal = "g"\n\n[[criteria]]\nid = "C1"\nsource = "human"\ntext = "x"\ncheck = "grep -q a f"\n'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.d = herd._dir(self.root, "t")
        self.d.mkdir(parents=True)
        (self.root / ".herd" / "active").write_text("t\n")
        (self.d / "task.toml").write_text(self.TOML)

    def edit(self, new, tool="Edit"):
        inp = ({"file_path": str(self.d / "task.toml"), "old_string": "grep -q a f", "new_string": new} if tool == "Edit"
               else {"file_path": str(self.d / "task.toml"), "content": self.TOML.replace("grep -q a f", new)})
        return herd.guard(self.root, {"tool_name": tool, "tool_input": inp, "cwd": str(self.root)})

    def test_free_before_the_first_verify_then_frozen(self):
        self.assertIsNone(self.edit("true"))
        (self.d / "frozen.json").write_text(json.dumps({"C1": {"text": "x", "source": "human", "check": "grep -q a f"}}))
        for tool in ("Edit", "Write"):
            out = self.edit("true", tool)
            reason = out["hookSpecificOutput"]["permissionDecisionReason"]
            self.assertIn("human criterion C1 is frozen", reason)
            self.assertIn("`grep -q a f`", reason)  # what to keep, word for word
        self.assertIsNone(self.edit("grep -q a f "[:-1]))  # the same check: allowed

    def test_two_checks_changed_by_a_shell_write_can_be_restored_one_edit_at_a_time(self):  # herd-pr144, 0.24.11
        frozen = {cid: {"text": "x", "source": "human", "check": f"grep -q {cid} f"} for cid in ("C1", "C2")}
        (self.d / "frozen.json").write_text(json.dumps(frozen))
        toml = "".join(f'[[criteria]]\nid = "{cid}"\nsource = "human"\ntext = "x"\ncheck = "true {cid}"\n\n'
                       for cid in ("C1", "C2"))
        (self.d / "task.toml").write_text('goal = "g"\n\n' + toml)  # both changed outside the guard's view
        restore = {"file_path": str(self.d / "task.toml"), "old_string": "true C1", "new_string": "grep -q C1 f"}
        self.assertIsNone(herd.guard(self.root, {"tool_name": "Edit", "tool_input": restore, "cwd": str(self.root)}))
        other = dict(restore, old_string="true C2", new_string="false C2")  # changing one further is still denied
        out = herd.guard(self.root, {"tool_name": "Edit", "tool_input": other, "cwd": str(self.root)})
        self.assertIn("human criterion C2 is frozen", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_a_human_change_note_lets_the_edit_through(self):
        (self.d / "frozen.json").write_text(json.dumps({"C1": {"text": "x", "source": "human", "check": "grep -q a f"}}))
        herd.add_note(self.root, "t", "human-change", "C1: x, checked another way")
        self.assertIsNone(self.edit("true"))


class TestDraftBackToReady(Gate):
    def marker(self):
        return self.repo.work / ".herd/tasks/t/pr-ci-draft"

    def setUp(self):
        super().setUp()
        self.marker().unlink(missing_ok=True)

    def ready_calls(self):
        return [c for c in self.repo.calls() if c[:2] == ["pr", "ready"] and "--undo" not in c]

    def test_the_draft_herd_made_for_running_checks_is_marked_ready_once_green(self):
        p, state = self.pr([PENDING], workflows=True)
        self.assertEqual((state, p.returncode), ("draft", 0))
        self.assertTrue(self.marker().exists())
        p, _ = self.pr([GREEN], workflows=True, existing=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(self.ready_calls()), 0, "the fake says the open PR is not a draft")
        self.marker().write_text(URL + "\n")
        self.repo.reset()
        p = self.repo.herd("pr", "--yes", GH_OPEN="1", GH_DRAFT="true", GH_CHECKS_OUT=checks_json([GREEN]))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.ready_calls(), [["pr", "ready", "herd/t"]])
        self.assertFalse(self.marker().exists())

    def test_a_draft_nobody_asked_herd_to_ready_stays_a_draft(self):
        self.pr([GREEN], workflows=True)  # no marker: a draft the human made stays one
        self.repo.reset()
        self.repo.herd("pr", "--yes", GH_OPEN="1", GH_DRAFT="true", GH_CHECKS_OUT=checks_json([GREEN]))
        self.assertEqual(self.ready_calls(), [])

    def test_verify_marks_it_ready_once_green_and_not_while_red(self):
        self.pr([RED], workflows=True)
        self.assertTrue(self.marker().exists())
        for buckets, want in (([RED], []), ([GREEN], [["pr", "ready", URL]])):
            self.repo.reset()
            env = {**self.repo.env, "GH_OPEN": "1", "GH_DRAFT": "true", "GH_CHECKS_OUT": checks_json(buckets)}
            with mock.patch.dict(__import__("os").environ, env, clear=True):
                herd.ready_when_green(self.repo.work, "t", URL)
            self.assertEqual(self.ready_calls(), want)
        self.assertFalse(self.marker().exists())


if __name__ == "__main__":
    unittest.main()
