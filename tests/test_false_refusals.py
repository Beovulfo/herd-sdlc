"""Refusals of correct work, and evidence the checks changed (0.24.3): the design model seen by the hook when the
sandbox hides the session log (#442), an other-reading fault named with its way out (#443), and a check that changes
the delivered files while it runs (#413)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import herd

HERD = str(Path(herd.__file__))


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)


def herd_cli(cwd, *args):
    return sh(cwd, sys.executable, HERD, *args)


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
            sh(self.root, "git", *cmd)
        (self.root / "README.md").write_text("x")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "init")


def line(ts, model, side=False):
    return json.dumps({"type": "assistant", "timestamp": ts, "isSidechain": side, "message": {"model": model}})


class SeenModels(Repo):
    """#442: the hook records the model changes; own_design reads them when the log itself cannot be read."""

    def task(self, record_log, changes):
        self.assertEqual(herd_cli(self.root, "init", "t", "goal", "--standard").returncode, 0)
        d = self.root / ".herd/tasks/t"
        start = json.loads((d / "start.json").read_text())
        start.update(session="/denied/by/the/sandbox.jsonl", models={"design": "haiku", "build": "haiku"})
        (d / "start.json").write_text(json.dumps(start))
        (d / "started").write_text("2026-12-20T13:15:16Z")
        (d / "red.json").write_text(json.dumps({"at": "2026-12-20T13:17:56Z"}))
        (self.root / ".git" / herd.SESSION_FILE).write_text(json.dumps({"log": record_log, "models": changes}))

    def test_the_hooks_record_counts_when_the_log_is_unreadable(self):
        self.task("/denied/by/the/sandbox.jsonl", [["2026-12-20T13:00:00Z", "claude-haiku-5-5"]])
        self.assertEqual(herd.own_design(self.root, "t"), "claude-haiku-5-5")
        self.assertNotIn("design-missing", " ".join(herd.design_problems(self.root, "t")))
        self.assertFalse(any("no design on haiku" in p for p in herd.design_problems(self.root, "t")))

    def test_another_model_in_the_window_does_not_count(self):
        self.task("/denied/by/the/sandbox.jsonl", [["2026-12-20T13:00:00Z", "claude-haiku-5-5"],
                                                     ["2026-12-20T13:16:00Z", "claude-sonnet-5-5"]])
        self.assertIsNone(herd.own_design(self.root, "t"))

    def test_a_record_of_another_session_does_not_count(self):
        self.task("/some/other/session.jsonl", [["2026-12-20T13:00:00Z", "claude-haiku-5-5"]])
        self.assertIsNone(herd.own_design(self.root, "t"))
        self.assertTrue(any("no design on haiku" in p for p in herd.design_problems(self.root, "t")))

    def test_model_changes_and_seen_models_match_log_models(self):
        log = self.root / "s.jsonl"
        log.write_text("\n".join([line("2026-12-20T13:00:00Z", "claude-haiku-5-5"),
                                  line("2026-12-20T13:10:00Z", "claude-haiku-5-5"),
                                  line("2026-12-20T13:11:00Z", "claude-sonnet-5-5", side=True),
                                  line("2026-12-20T13:20:00Z", "claude-sonnet-5-5"), "not json"]))
        changes = herd.model_changes(log)
        self.assertEqual(changes, [["2026-12-20T13:00:00Z", "claude-haiku-5-5"],
                                   ["2026-12-20T13:20:00Z", "claude-sonnet-5-5"]])
        for since, until in ((None, None), ("2026-12-20T13:05:00Z", "2026-12-20T13:15:00Z"),
                             ("2026-12-20T13:05:00Z", "2026-12-20T13:30:00Z")):
            a, b = herd._when(since) if since else None, herd._when(until) if until else None
            self.assertEqual(sorted(set(herd.seen_models(changes, a, b))), sorted(set(herd.log_models(log, a, b))))


class FrozenOtherReading(unittest.TestCase):
    """#443: an attack failing on the frozen-note rule names that fault and its way out, not a failing command."""

    def test_the_fault_is_named(self):
        fault = herd._owned_diff({"files": {}, "note": {"text": "n/a"}}, {}, {"text": "n/a: longer"})
        self.assertIn("herd note --owned-changed", fault)
        ok = {"status": "passing", "check": "c", "at": "x", "refuses": "r", "example": "e", "expect": "x"}
        attacks = [{**ok, "attack": a} for a in herd.ATTACKS if a != "other-reading"]
        attacks.append({"attack": "other-reading", "status": "failing", "owned_fault": fault, "program_fault": fault,
                        "at": "y", "text": "n/a: longer"})
        out = " ".join(herd.attack_problems(".", "t", {"route": "standard", "attacks": attacks, "owned": True,
                                                       "risk": {"effective": "medium"}}))
        self.assertIn("herd note --owned-changed", out)
        self.assertNotIn("its command fails", out)
        self.assertNotIn("other-reading has no --", out)


class ChecksChangeWork(Repo):
    """#413: a check that changes a delivered file while it runs is refused; scratch output is not."""

    def run_task(self, check):
        self.assertEqual(herd_cli(self.root, "init", "t", "goal", "--quick", check).returncode, 0)
        herd_cli(self.root, "verify", "--red")
        (self.root / "result").write_text("good\n")
        herd_cli(self.root, "verify")
        return herd_cli(self.root, "done")

    def test_a_check_that_rewrites_the_result_is_refused(self):
        p = self.run_task("grep -qx good result && printf bad > result")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("the checks changed result while they ran", p.stderr)

    def test_a_check_that_rewrites_a_tracked_file_is_refused(self):
        p = self.run_task("grep -qx good result && echo y >> README.md")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("the checks changed README.md", p.stderr)

    def test_scratch_output_is_allowed_on_every_verify(self):
        self.assertEqual(herd_cli(self.root, "init", "t", "goal", "--quick",
                                  "grep -qx good result && date +%s%N > scratch.out").returncode, 0)
        herd_cli(self.root, "verify", "--red")
        (self.root / "result").write_text("good\n")
        herd_cli(self.root, "verify")
        herd_cli(self.root, "verify", "--fresh")  # scratch.out now exists and changes again
        p = herd_cli(self.root, "done")
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_stable_check_passes(self):
        self.assertEqual(self.run_task("grep -qx good result").returncode, 0)


class IgnoredDeliverable(Repo):
    """#412: a gitignored file a check names is part of the evidence."""

    def setUp(self):
        super().setUp()
        (self.root / ".gitignore").write_text("result\n.env\n")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", "ignore")
        self.assertEqual(herd_cli(self.root, "init", "t", "goal", "--quick", "grep -qx good result").returncode, 0)
        herd_cli(self.root, "verify", "--red")
        (self.root / "result").write_text("good\n")
        herd_cli(self.root, "verify")

    def test_a_change_after_verify_is_stale(self):
        (self.root / "result").write_text("bad\n")
        p = herd_cli(self.root, "done")
        self.assertEqual(p.returncode, 1)
        self.assertIn("stale", p.stderr)
        self.assertIn("C1 failing", herd_cli(self.root, "verify").stdout)  # verify does not keep the old evidence

    def test_unchanged_passes(self):
        self.assertEqual(herd_cli(self.root, "done").returncode, 0)

    def test_secrets_are_never_hashed(self):
        (self.root / ".env").write_text("TOKEN=x")
        task = self.root / ".herd/tasks/t/task.toml"
        task.write_text(task.read_text().replace("grep -qx good result", "grep -q TOKEN .env && grep -qx good result"))
        self.assertEqual(sorted(herd.named_files(self.root, "t")), ["result"])

    def test_a_long_inline_program_is_not_a_path(self):
        # 0.24.4 CE smoke (herd-184): a `python3 -c "<long code>"` word raised "File name too long" in verify
        task = self.root / ".herd/tasks/t/task.toml"
        code = "import sys; " + "x = 1; " * 60 + "sys.exit(0)"
        task.write_text(task.read_text().replace("grep -qx good result",
                                                 f"python3 -c '{code}' && grep -qx good result"))
        self.assertEqual(sorted(herd.named_files(self.root, "t")), ["result"])


if __name__ == "__main__":
    unittest.main()
