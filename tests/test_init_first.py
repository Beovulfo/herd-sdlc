"""The guard denies edits made after /herd:run before `herd init` (rule guard-init-first). Eval runs on Haiku
skipped `herd init` and edited the code straight away, so nothing Herd checks ever ran. Session logs are written
by hand, in the layout Claude Code writes; no model runs."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_herd_cli import committed_repo
from tests.test_request_from_log import command, user

INIT = 'python3 "/p/scripts/herd.py" init fix-x "fix x" --request "fix x"'


def bash(cmd, uid):
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": uid, "name": "Bash", "input": {"command": cmd}}]}})


def result(uid, error=False):
    return json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": uid, "content": "ok", "is_error": error}]}})


class InitFirst(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "repo"
        self.root.mkdir()
        committed_repo(self.root)
        self.log = self.root.parent / "s.jsonl"
        patch = mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.root)})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("HERD_HOST", None)

    def hook(self, path="src/app.py", tool="Write"):
        return {"cwd": str(self.root), "tool_name": tool, "transcript_path": str(self.log),
                "tool_input": {"notebook_path" if tool == "NotebookEdit" else "file_path": str(self.root / path)}}

    def edit(self, *lines, **kw):
        self.log.write_text("".join(x + "\n" for x in lines), encoding="utf-8")
        return herd.guard(None, self.hook(**kw))

    def assertDenied(self, out):
        self.assertIsNotNone(out)
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("herd init", reason)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_an_edit_after_herd_run_without_init_is_denied(self):
        for tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            self.assertDenied(self.edit(user(command("fix the bug")), tool=tool))
        self.assertDenied(self.edit(user(command("fix x")), bash("ls && git log", "a1"), result("a1")))

    def test_init_or_reopen_that_succeeded_allows_edits(self):
        self.assertIsNone(self.edit(user(command("fix x")), bash(INIT, "a1"), result("a1")))
        self.assertIsNone(self.edit(user(command("fix x")), bash("python3 /p/herd.py reopen fix-x", "a1"), result("a1")))
        self.assertIsNone(self.edit(user(command("fix x")), bash(INIT.replace("herd.py\"", "herd.py"), "a1"),
                                    result("a1")))

    def test_an_edit_after_a_passing_herd_done_is_denied_until_reopen(self):
        """0.21.6, the 0.21.4 rerun (herd-pr187): the run passed `herd done`, kept editing, and left a herd.py that
        fails on import in the tree that was scored."""
        done = 'python3 "/p/scripts/herd.py" verify && python3 "/p/scripts/herd.py" done'
        out = self.edit(user(command("fix x")), bash(INIT, "a1"), result("a1"), bash(done, "a2"), result("a2"))
        self.assertIsNotNone(out)
        self.assertIn("herd reopen", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIn("passed `herd done`", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIsNone(self.edit(user(command("fix x")), bash(INIT, "a1"), result("a1"), bash(done, "a2"),
                                    result("a2"), bash("python3 /p/herd.py reopen fix-x", "a3"), result("a3")))
        self.assertIsNone(self.edit(user(command("fix x")), bash(INIT, "a1"), result("a1"), bash(done, "a2"),
                                    result("a2", error=True)))  # a refused done changes nothing
        self.assertIsNone(self.edit(user(command("fix x")), bash(INIT, "a1"), result("a1"), bash(done, "a2"),
                                    result("a2"), bash(INIT.replace("fix-x", "next"), "a3"), result("a3")))
        with mock.patch.dict(os.environ, {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": "guard"}):
            self.assertIsNone(self.edit(user(command("fix x")), bash(INIT, "a1"), result("a1"), bash(done, "a2"),
                                        result("a2")))

    def test_a_failed_init_does_not_count(self):
        self.assertDenied(self.edit(user(command("fix x")), bash(INIT, "a1"), result("a1", error=True)))
        self.assertDenied(self.edit(user(command("fix x")), bash(INIT, "a1")))  # no result yet

    def test_a_new_herd_run_needs_its_own_init(self):
        self.assertDenied(self.edit(user(command("fix x")), bash(INIT, "a1"), result("a1"), user(command("now y"))))

    def test_sessions_without_herd_run_and_edits_outside_the_project_are_allowed(self):
        self.assertIsNone(self.edit(user("fix the bug please")))
        self.assertIsNone(self.edit(user("please run <command-name>/herd:run</command-name> later")))  # not anchored
        self.assertIsNone(self.edit(json.dumps({"type": "user", "isSidechain": True,
                                                "message": {"content": command("x")}})))
        outside = self.root.parent / "plan.md"
        self.assertIsNone(self.edit(user(command("fix x")), path=str(outside)))
        self.assertIsNone(herd.guard(None, {**self.hook(), "transcript_path": str(self.root / "missing.jsonl")}))
        with mock.patch.dict(os.environ, {"HERD_HOST": "codex"}):
            self.assertIsNone(self.edit(user(command("fix x"))))

    def test_bad_log_lines_are_skipped(self):
        self.assertDenied(self.edit("not json herd", '{"type":"user","message":"herd"}', "[" * 10000 + "herd",
                                    user(command("fix x")), '{"type":"assistant","message":{"content":[1,"herd"]}}'))

    def test_the_rule_can_be_switched_off_in_a_benchmark(self):
        with mock.patch.dict(os.environ, {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": "guard"}):
            self.assertIsNone(self.edit(user(command("fix x"))))

    def test_the_hook_denies_from_the_command_line(self):
        self.log.write_text(user(command("fix x")) + "\n", encoding="utf-8")
        p = subprocess.run([sys.executable, str(Path(herd.__file__)), "guard"], cwd=self.root, capture_output=True,
                           text=True, input=json.dumps(self.hook()))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertDenied(json.loads(p.stdout))
        self.assertFalse((self.root / ".herd").exists())  # no task, so no note is written
        for cmd, denied in (("echo hi > src/app.py", True), ("ls src && git diff", False), ("python3 -m unittest", False)):
            hook = {**self.hook(), "tool_name": "Bash", "tool_input": {"command": cmd}}
            p = subprocess.run([sys.executable, str(Path(herd.__file__)), "guard"], cwd=self.root, capture_output=True,
                               text=True, input=json.dumps(hook))
            self.assertEqual(p.returncode, 0, p.stderr)
            if denied:
                self.assertDenied(json.loads(p.stdout))
            else:
                self.assertEqual(p.stdout, "", cmd)


class InitFirstBash(unittest.TestCase):
    """0.23.1: Sonnet eval runs (herd-pr1, herd-118, herd-125) skipped `herd init` and made every edit through Bash
    (`sed -i`, a python heredoc), which the guard did not see. A shell write into the project now counts as an edit."""

    setUp, assertDenied = InitFirst.setUp, InitFirst.assertDenied

    def run_bash(self, cmd, *lines):
        self.log.write_text("".join(x + "\n" for x in (user(command("fix x")),) + lines), encoding="utf-8")
        return herd.guard(None, {"cwd": str(self.root), "tool_name": "Bash", "transcript_path": str(self.log),
                                 "tool_input": {"command": cmd}})

    def test_shell_writes_into_the_project_are_denied_before_init(self):
        heredoc = "python3 - <<'PY'\nimport pathlib\np = pathlib.Path('src/app.py')\np.write_text('x')\nPY"
        for cmd in ("sed -i 's/a/b/' src/app.py", "sed -i.bak -e 's/a/b/' src/app.py", "cat > src/new.py <<'EOF'\nx\nEOF",
                    "echo x >> README.md", "printf x | tee src/app.py", "cp /tmp/x src/app.py", "mv a.py b.py",
                    heredoc, "python3 -c \"open('src/app.py', 'w').write('x')\"",
                    "node -e \"require('fs').writeFileSync('out.js', 'x')\"", "perl -pi -e 's/a/b/' src/app.py",
                    "git apply fix.diff", "cd src && echo x > app.py", f"echo x > {self.root}/src/app.py"):
            self.assertDenied(self.run_bash(cmd))

    def test_read_only_commands_and_writes_outside_the_project_pass(self):
        for cmd in ("ls -la && git status && git diff", "grep -rn foo src 2>/dev/null | head", "cat src/app.py",
                    "python3 -m unittest discover -s tests 2>&1 | tail -5", "sed -n '1,20p' src/app.py",
                    "sed 's/a/b/' src/app.py > /tmp/out", "echo x > /tmp/notes.md", "cd /tmp && echo x > y",
                    "python3 - <<'PY'\nprint(open('src/app.py').read())\nPY", "git apply --check fix.diff",
                    "python3 -c \"open('/tmp/x', 'w').write('1')\"", "sed -i 's/a/b/' /tmp/x",
                    INIT, 'python3 "/p/scripts/herd.py" status'):
            self.assertIsNone(self.run_bash(cmd), cmd)

    def test_writes_under_a_variable_folder_outside_the_project_pass(self):
        """0.23.1 CE, herd-116 rerun: Haiku tried an idea in a scratch repo under $TMPDIR and was denied, because
        `cd "$TMPDIR"` was read as a folder named `$TMPDIR` inside the project."""
        cmd = 'cd "$TMPDIR" && rm -rf hx && mkdir hx && cd hx && printf "x" > m.py && git init -q'
        with mock.patch.dict(os.environ, {"TMPDIR": str(self.root.parent / "scratch")}):
            self.assertIsNone(self.run_bash(cmd))
        with mock.patch.dict(os.environ, {"TMPDIR": str(self.root)}):
            self.assertDenied(self.run_bash(cmd))  # the variable names the project: a project write
        env = {k: v for k, v in os.environ.items() if k != "TMPDIR"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertIsNone(self.run_bash(cmd))  # unset: an unknown folder, not the project
            self.assertIsNone(self.run_bash('printf x > "$NOPE/m.py"'))
            self.assertDenied(self.run_bash(f'cd "$NOPE" && printf x > {self.root}/src/app.py'))

    def test_herd_done_inside_a_quoted_argument_is_not_a_run(self):
        """The same run: a grep for the text "herd done" was read as a passing `herd done`."""
        grep = 'grep -rn "herd done" plugin/ | head'
        out = self.run_bash("sed -i 's/a/b/' src/app.py", bash(INIT, "a1"), result("a1"), bash(grep, "a2"), result("a2"))
        self.assertIsNone(out)
        out = self.run_bash("sed -i 's/a/b/' src/app.py", bash(grep, "a2"), result("a2"))
        self.assertNotIn("passed `herd done`", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertDenied(out)

    def test_shell_writes_pass_after_init_and_are_denied_after_done(self):
        self.assertIsNone(self.run_bash("sed -i 's/a/b/' src/app.py", bash(INIT, "a1"), result("a1")))
        out = self.run_bash("sed -i 's/a/b/' src/app.py", bash(INIT, "a1"), result("a1"),
                            bash('python3 "/p/scripts/herd.py" done', "a2"), result("a2"))
        self.assertIn("herd reopen", out["hookSpecificOutput"]["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
