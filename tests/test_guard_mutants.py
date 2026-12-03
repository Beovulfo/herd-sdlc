"""The PreToolUse guard: tests for what the mutation run of issue #157 found no test would catch (`python3
tests/mutate.py guard`). Each names the rule it pins."""
import json
import shutil
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_herd_guard import Base

SESSION = ("Herd guard: Claude Code's session logs are read by Herd and written only by Claude Code. Ask the human "
           "one question and stop.")
PLUGIN = ("Herd guard: the installed Herd plugin (its hooks and skills) is not edited during a task. Ask the human "
          "one question and stop.")


class GuardCase(Base):
    def reason(self, out):
        return self.assertDenied(out)

    def notes(self):
        path = self.root / ".herd/tasks/t1/notes.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


class TestSessionLogs(GuardCase):
    """The session logs Herd reads: no test covered this rule before the mutation run."""

    def setUp(self):
        super().setUp()
        self.logs = Path(self.tmp.name + "-logs").resolve()
        (self.logs / "s1" / "subagents").mkdir(parents=True)
        (self.logs / "memory").mkdir()
        self.addCleanup(shutil.rmtree, self.logs)

    def hook(self, tool, inp, cwd=None):
        return herd.guard(self.root, {"cwd": str(cwd or self.root), "tool_name": tool, "tool_input": inp,
                                      "transcript_path": str(self.logs / "s1.jsonl")})

    def test_logs_and_subagent_logs_are_denied_to_edits_and_shell_writes(self):
        for path in (self.logs / "s1.jsonl", self.logs / "other.jsonl", self.logs / "s1/subagents/agent-1.txt"):
            with self.subTest(path=str(path)):
                self.assertEqual(self.reason(self.hook("Write", {"file_path": str(path)})), SESSION)
                self.assertEqual(self.reason(self.hook("Bash", {"command": f"echo x > {path}"})), SESSION)
        self.assertEqual(self.notes()[-1]["text"], "Bash: session log")

    def test_a_relative_path_is_read_from_the_cd_for_bash_and_the_cwd_for_edits(self):
        self.assertEqual(self.reason(self.hook("Bash", {"command": f"cd {self.logs} && touch s1.jsonl"})), SESSION)
        self.assertEqual(self.reason(self.hook("Edit", {"file_path": "s1.jsonl"}, cwd=self.logs)), SESSION)
        self.assertIsNone(self.hook("Bash", {"command": "touch s1.jsonl"}))  # in the project: a plain file

    def test_memory_and_other_files_beside_the_logs_stay_free(self):
        for path in (self.logs / "memory/MEMORY.md", self.logs / "notes.txt", Path(str(self.logs) + "x") / "a.jsonl"):
            with self.subTest(path=str(path)):
                self.assertIsNone(self.hook("Write", {"file_path": str(path)}))

    def test_no_transcript_path_protects_no_logs(self):
        for logs in (None, "", 7):
            with self.subTest(logs=logs):
                hook = {"cwd": str(self.root), "tool_name": "Write", "transcript_path": logs,
                        "tool_input": {"file_path": str(self.logs / "s1.jsonl")}}
                self.assertIsNone(herd.guard(self.root, hook))


class TestPlugin(GuardCase):
    def test_the_plugin_folder_itself_and_its_files_have_the_exact_reason(self):
        plugin = Path(self.tmp.name + "-plugin").resolve()
        (plugin / "skills").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, plugin)
        with mock.patch.dict("os.environ", {"CLAUDE_PLUGIN_ROOT": str(plugin)}):
            for path in (plugin, plugin / "skills/x.md"):
                self.assertEqual(self.reason(self.edit(path)), PLUGIN)
            self.assertIsNone(self.edit(Path(str(plugin) + "-other") / "x.md"))
            self.assertEqual(self.notes()[-1]["text"], "Edit: Herd plugin")


class TestTaskState(GuardCase):
    def test_a_cancelled_task_is_not_guarded(self):  # exists() or cancelled(), not and
        (self.root / ".herd/tasks/t1/cancelled").write_text(json.dumps({"at": "2026-11-28T00:00:00Z", "reason": "x"}))
        self.assertTrue(herd.cancelled(self.root, "t1"))
        self.assertIsNone(self.bash("git push"))

    def test_no_cwd_means_the_project(self):
        out = herd.guard(self.root, {"tool_name": "Bash", "tool_input": {"command": "touch .herd/active"}})
        self.assertIn(".herd/active", self.reason(out))

    def test_background_agent_reason_and_note(self):  # headless: an omitted value is denied (issue #213)
        with mock.patch.dict("os.environ", {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
            out = herd.guard(self.root, {"tool_name": "Agent", "tool_input": {"subagent_type": "herd:herd-builder"}})
        self.assertEqual(self.reason(out), "Herd guard: `herd:herd-builder` cannot run in the background (received no `run_in_background`): call the "
                                           "Agent tool again with `run_in_background: false`.")
        self.assertEqual(self.notes()[-1]["text"], "Agent: background herd:herd-builder")

    def test_a_denial_whose_note_fails_says_so_on_stderr(self):
        with mock.patch.object(herd, "add_note", side_effect=OSError("disk full")), \
                mock.patch("sys.stderr") as err:
            self.reason(self.bash("git push"))
        text = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertIn("herd guard: denied, but the guard note could not be written: OSError('disk full')", text)

    def test_an_unknown_rule_gets_the_irreversible_reason(self):
        (self.root / "herd.toml").write_text('[guard]\ndeny_commands = ["make deploy"]\n')
        self.assertEqual(self.reason(self.bash("make deploy")), "Herd guard: `make deploy` is not allowed during a "
                         "task. It is irreversible: ask the human one question and stop.")

    def test_a_hook_command_reason(self):
        self.assertEqual(self.reason(self.bash("python3 /x/scripts/herd.py preinit")),
                         "Herd guard: `herd preinit` runs only as a Claude Code hook, with Claude Code's own input.")
        self.assertIsNone(self.bash("make preinit"))  # only after a word that names herd

    def test_a_bare_cd_never_breaks_the_chain(self):
        self.assertIn("git push", self.reason(self.bash("cd; git push")))


class TestCommandShapes(GuardCase):
    def test_capital_r_is_recursive(self):
        for cmd in ("rm -Rf /", "rm -fR ~", "rm -R -f ."):
            with self.subTest(cmd=cmd):
                self.reason(self.bash(cmd))

    def test_long_flags_by_prefix_and_with_values(self):
        for cmd in ("git clean --force=1", "git push --force-with-lease=x", "git clean --forc"):
            with self.subTest(cmd=cmd):
                self.reason(self.bash(cmd))
        self.assertIsNone(self.bash("git clean -- -f"))  # after `--` a path, not a flag

    def test_one_letter_rule_flags_only_in_clusters(self):
        self.assertIsNone(self.bash("git commit -m n"))  # `n` is a value, not -n
        self.reason(self.bash("git commit -qn -m x"))

    def test_owner_and_group_changes_and_sed_in_place_on_state(self):
        for cmd in ("chown me .herd/active", "chgrp staff .herd/active", "chmod 400 .herd/active",
                    "sed -i.bak s/a/b/ .herd/active", "sed --in-place s/a/b/ .herd/active",
                    "chmod 400 x > .herd/active", "git rm .herd/active", "ln -s x .herd/active",
                    "dd if=x of=.herd/active", "cp a b .herd/active", "rsync a .herd/active"):
            with self.subTest(cmd=cmd):
                self.assertIn(".herd/active", self.reason(self.bash(cmd)))
        for cmd in ("cp .herd/active x", "ln -s .herd/active x", "git rm --cached .herd/active", "sed s/a/b/ .herd/active",
                    "cat < .herd/active", "dd if=.herd/active of=x"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))

    def test_shell_text_escapes_comments_and_heredocs(self):
        self.assertIsNone(self.bash("echo \\# x; ls # git push"))
        self.reason(self.bash("echo \\#; git push"))
        self.assertIsNone(self.bash("echo a\\\ngit push"))  # a line continuation: `echo a git push`, one command
        self.reason(self.bash("cat <<EOF\ntext\nEOF\ngit push"))
        self.assertIsNone(self.bash("cat <<EOF\ngit push\nEOF\nls"))
        self.reason(self.bash("cat <<A <<B\na\nA\nb\nB\ngit push"))  # two heredocs on one line
        self.reason(self.bash("echo $'it\\'s'; git push"))
        self.reason(self.bash("(ls) && git push"))
        self.reason(self.bash("echo `git push`"))
        self.reason(self.bash("ls #c\ngit push"))
        self.reason(self.bash("#c\ngit push"))
        self.reason(self.bash("echo \\\\# x; git push"))

    def test_relative_path_hits_only_this_folder_or_above(self):
        sub = self.root / "sub"
        sub.mkdir()
        self.reason(self.bash("rm -rf ..", cwd=sub))
        self.assertIsNone(self.bash("rm -rf ../subx", cwd=sub))
        self.assertIsNone(self.bash(f"rm -rf {self.root}x"))

    def test_env_assignments_and_quoted_fallback(self):
        self.reason(self.bash("Ab_1=x git push"))
        self.reason(self.bash("echo 'unbalanced; git push"))
        self.reason(self.bash("x=$(git push)"))

    def test_a_rule_with_a_subcommand_needs_it_in_place(self):
        (self.root / "herd.toml").write_text('[guard]\ndeny_commands = ["make Deploy"]\n')
        self.reason(self.bash("make Deploy"))
        self.assertIsNone(self.bash("make deploy"))
        self.assertFalse(herd._rule_hit("", ["git", "push"], str(self.root)))
        self.assertFalse(herd._rule_hit("git push", [], str(self.root)))

    def test_a_broken_herd_toml_keeps_the_defaults(self):
        (self.root / "herd.toml").write_text("[guard\n")
        self.reason(self.bash("git push"))


class TestRound2(GuardCase):
    """The second look at the guard survivors: shapes where a mutant denies too much or too little."""

    def test_comments_are_found_only_outside_quotes_and_words(self):
        for cmd in ("echo 'a #'; git push", 'echo "a #"; git push', "echo $'a #'; git push",
                    'echo "$(echo \'a #\')"; git push', 'echo "a\\"; git push', "X#; git push",
                    "echo 'a\\' # x\ngit push", "ls # a\ngit push\nls # b", "git pu\\sh", "git \\\npush",
                    "ab=1 git push", "cat <<A\na\nA\ncat <<B\nb\nB\ngit push", "rm -rf -- .."):
            with self.subTest(cmd=cmd):
                self.reason(self.bash(cmd, cwd=self.root / "sub" if cmd.endswith("..") else None))
        for cmd in (" # git push", "#a; git push", "(ls) # x; git push", "echo 'a\\' # x; git push",
                    "x=$(cat <<EOF\ngit push\nEOF\n)", "echo 'a; gitX push", "git log push", "git --help push"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))

    def setUp(self):
        super().setUp()
        (self.root / "sub").mkdir()

    def test_relative_names_below_the_folder_are_free(self):
        self.assertIsNone(self.bash(f"rm -rf {self.root}X", cwd=self.root / "sub"))

    def test_custom_rule_flags(self):
        (self.root / "herd.toml").write_text('[guard]\ndeny_commands = ["tool --q", "tool -abc"]\n')
        self.reason(self.bash("tool --q"))
        self.reason(self.bash("tool -abc"))
        for cmd in ("tool -q", "tool -cba"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))
        self.assertIsNone(self.bash("git clean -R"))
        self.reason(self.bash("git clean --force=a=b"))

    def test_more_written_paths(self):
        for cmd in ("dd of=.herd/active if=x", "rsync a b .herd/active", "git rm x > .herd/active",
                    "touch x > .herd/active", "chmod 400 a > .herd/active"):
            with self.subTest(cmd=cmd):
                self.assertIn(".herd/active", self.reason(self.bash(cmd)))
        for cmd in ("ln -s .herd/active", "echo x >"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))

    def test_rule_names_in_notes_and_reasons(self):
        self.reason(self.edit(self.root / ".herd/tasks/t1/evidence.json"))
        self.reason(self.edit(self.root / ".herd/active"))
        self.assertEqual([n["text"] for n in self.notes()][-2:], ["Edit: evidence.json", "Edit: .herd/active"])
        self.assertEqual(self.reason(self.edit(self.root / ".env")), "Herd guard: `.env` is protected (`**/.env`, a "
                         "Herd default or `[guard] protected_paths`). Ask the human one question and stop.")
        self.assertIsNone(self.edit(self.root / ".herd/*/x"))

    def test_no_root_and_herd_inside_its_own_project(self):
        self.assertIsNone(herd.guard(None, {"tool_name": "Bash", "tool_input": {"command": "git push"}}))
        with mock.patch.dict("os.environ", {"CLAUDE_PLUGIN_ROOT": str(self.root / "plugin")}):
            self.assertIsNone(self.edit(self.root / "plugin/skills/x.md"))

    def test_a_long_note_error_is_cut_to_300_characters(self):
        with mock.patch.object(herd, "add_note", side_effect=OSError("x" * 400)), mock.patch("sys.stderr") as err:
            self.reason(self.bash("git push"))
        self.assertEqual(len(err.write.call_args_list[0].args[0]), 300)
