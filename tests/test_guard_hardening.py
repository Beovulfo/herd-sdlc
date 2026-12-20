"""The guard and hooks after the end-to-end review (0.23.5): inputs the agent controls never switch the guard off,
shell writes that delete or rewrite Herd's state are seen, and harmless commands stay allowed."""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from scripts import herd
from tests.test_herd_guard import Base


class TestGuardStaysOn(Base):
    def test_cancelled_folder_does_not_end_the_task(self):
        (herd._dir(self.root, "t1") / "cancelled").mkdir()
        self.assertIsNone(herd.cancelled(self.root, "t1"))
        self.assertDenied(self.bash("git push"))

    def test_writes_under_a_state_name_are_denied(self):
        self.assertDenied(self.edit(herd._dir(self.root, "t1") / "cancelled" / "x", "Write"))
        self.assertDenied(self.bash("mkdir -p .herd/tasks/t1/cancelled && touch .herd/tasks/t1/cancelled/x"))

    def test_herd_toml_that_is_not_utf8_keeps_the_defaults(self):
        (self.root / "herd.toml").write_bytes(b"\xff\xfe")
        self.assertEqual(herd.guard_config(self.root)[1], list(herd.GUARD_COMMANDS))
        self.assertDenied(self.bash("git push"))

    def test_bad_hook_input_is_an_empty_hook(self):
        for raw in ("", "[]", "null", '"s"', "{", "\udcff"):
            self.assertEqual(herd._hook_input(raw), {}, raw)

    def test_hook_verbs_exit_0_on_bad_input(self):
        for verb in herd.HOOK_VERBS:
            for raw in ("[]", "null", '{"cwd": 123, "tool_input": {"file_path": 5}}'):
                p = subprocess.run([sys.executable, herd.__file__, verb], cwd=self.root, input=raw,
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual(p.returncode, 0, (verb, raw, p.stderr))
                self.assertNotIn("Traceback", p.stderr, (verb, raw))

    def test_unreadable_commands_are_denied_during_a_task(self):
        self.assertIn("too long or nested too deep", self.assertDenied(self.bash("($((" * 3000)))
        self.assertIn("too long", self.assertDenied(self.bash("echo " + "a " * herd.GUARD_MAX_CHARS)))


class TestShellWrites(Base):
    def test_state_deletes_and_rewrites_are_denied(self):
        for cmd in ("rm .herd/{active,x}", "rm .he*/active", "rm -r .h*", "unlink .herd/active", "shred .herd/active",
                    "find .herd -delete", "find .herd -name active -exec rm {} +", "find . -name active -delete",
                    "perl -pi -e 's/t1/x/' .herd/active", "patch .herd/active < p.diff",
                    "cp -t .herd/tasks/t1 /tmp/evidence.json", "install --target-directory=.herd/tasks/t1 e.json",
                    "stdbuf -o0 git push", "builtin command git push", "cd -- . && git push"):
            self.assertDenied(self.bash(cmd), cmd)

    def test_harmless_commands_stay_allowed(self):
        for cmd in ("git push -n", "git push --dry-run origin x", "rm src/*.pyc", "find . -name '*.pyc' -delete",
                    "perl -pi -e 's/a/b/' src/app.py", "cp -t build src/a.py", "git commit -m push -a",
                    "find src -type f -exec rm {} +", "find .herd -exec cat {} +", "find . -type d -empty -delete -name build"):
            self.assertIsNone(self.bash(cmd), cmd)

    def test_git_c_from_outside_finds_the_task(self):
        hook = {"cwd": "/", "tool_name": "Bash", "tool_input": {"command": f"git -C {self.root} push"}}
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": ""}):
            self.assertEqual(herd.guard_root(hook), self.root)
            hook["tool_input"]["command"] = f"pushd {self.root}; git push"
            self.assertEqual(herd.guard_root(hook), self.root)


class TestScriptWrites(unittest.TestCase):
    def test_reading_a_file_named_a_is_not_a_write(self):
        self.assertEqual(herd._bash_writes("""python3 -c 'print(open("app.py").read())'""", "/p"), [])

    def test_escaped_quotes_are_still_a_write(self):
        self.assertEqual(herd._bash_writes("""python3 -c "open(\\"a.py\\", \\"w\\").write('1')" """, "/p"), ["/p/a.py"])


class TestInitTarget(unittest.TestCase):
    def test_the_slug_skips_option_values_and_follows_cd(self):
        h = "python3 /x/scripts/herd.py"
        self.assertEqual(herd._init_target(f'{h} init --quick true demo "goal"', "/p"), (herd.Path("/p"), "demo"))
        self.assertEqual(herd._init_target(f'{h} init --request "fix bug" demo g', "/p")[1], "demo")
        self.assertEqual(herd._init_target(f"cd /q; {h} init demo g", "/p"), (herd.Path("/q"), "demo"))
        self.assertIsNone(herd._init_target(f"{h} status", "/p"))


class TestLintHook(Base):
    def test_bad_lint_config_never_raises(self):
        herd.Path(self.root / "a.py").write_text("x = 1\n")
        hook = {"cwd": str(self.root), "tool_name": "Edit", "tool_input": {"file_path": str(self.root / "a.py")}}
        (self.root / "herd.toml").write_text('[lint]\ncommand = "false"\ntimeout_s = "5"\nglobs = "*.py"\n')
        self.assertIn("exit 1", json.dumps(herd.lint(hook)))
        for bad in ([], None, "s", {"cwd": 1, "tool_input": {"file_path": 2}}):
            self.assertIsNone(herd.lint(bad if isinstance(bad, dict) else herd._hook_input(json.dumps(bad))))


if __name__ == "__main__":
    unittest.main()
