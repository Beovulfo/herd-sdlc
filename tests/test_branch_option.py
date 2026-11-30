"""`herd init <slug> "<goal>" --branch <name>`: a task on a branch of the user's choice instead of herd/<slug>.

Temporary repositories with a bare local origin and the fake `gh` of tests.test_pr_flags.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd
from tests.test_herd_cli import run_herd
from tests.test_pr_flags import GH

NAME = "feat/ABC-123/add-login"
IDENT = ("-c", "user.email=a@b", "-c", "user.name=a")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        self.work, self.origin, self.log = d / "w", d / "o.git", d / "gh.log"
        self.work.mkdir()
        (d / "bin").mkdir()
        (d / "bin" / "gh").write_text(GH)
        (d / "bin" / "gh").chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ("GH_OPEN", "GH_FAIL")}
        self.env.update(PATH=f"{d / 'bin'}{os.pathsep}{os.environ['PATH']}", GH_LOG=str(self.log))
        self.git("init", "-q", "-b", "main", "--bare", str(self.origin), cwd=d)
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", str(self.origin))
        self.git(*IDENT, "commit", "-q", "--allow-empty", "-m", "i")
        self.addCleanup(subprocess.run, ["git", "worktree", "prune"], cwd=self.work, capture_output=True)

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.work, check=True, capture_output=True,
                              text=True).stdout.strip()

    def herd(self, *args, cwd=None):
        with mock.patch.dict(os.environ, self.env, clear=True):
            return run_herd(cwd or self.work, *args)

    def head(self, cwd=None):
        return self.git("rev-parse", "--abbrev-ref", "HEAD", cwd=cwd)

    def pushed(self, name):
        return subprocess.run(["git", "--git-dir", str(self.origin), "rev-parse", "--verify", "-q",
                               f"refs/heads/{name}"], capture_output=True).returncode == 0

    def calls(self):
        return [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []


class TestPlainInit(Base):
    def test_switches_to_the_chosen_branch_and_stores_it(self):
        p = self.herd("init", "login", "Add login", "--branch", NAME)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.head(), NAME)
        self.assertIn(f"switched to new branch {NAME}, cut from main", p.stdout)
        task = self.work / ".herd/tasks/login"
        self.assertEqual((task / "branch").read_text().strip(), NAME)
        self.assertEqual((task / "base").read_text().strip(), "main")
        self.assertEqual(herd.task_branch_name(self.work, "login"), NAME)

    def test_flag_position_does_not_matter(self):
        p = self.herd("init", "--branch", NAME, "login", "Add login")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.head(), NAME)

    def test_default_is_unchanged(self):
        p = self.herd("init", "login", "Add login")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.head(), "herd/login")
        self.assertFalse((self.work / ".herd/tasks/login/branch").exists())
        self.assertEqual(herd.task_branch_name(self.work, "login"), "herd/login")

    def test_stays_on_the_current_branch_when_it_is_the_chosen_one(self):
        self.git("switch", "-q", "-c", NAME)
        p = self.herd("init", "login", "Add login", "--branch", NAME)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.head(), NAME)
        self.assertEqual((self.work / ".herd/tasks/login/branch").read_text().strip(), NAME)

    def refused(self, name, *extra):
        p = self.herd("init", "login", "Add login", "--branch", name, *extra)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertNotIn("Traceback", p.stderr)
        self.assertFalse((self.work / ".herd/tasks/login").exists())  # nothing was made
        self.assertEqual(self.head(), "main")
        return p.stderr

    def test_refuses_an_invalid_name(self):
        for bad in ("bad name", "a..b", "feat/", "-x", "@{-1}", "x.lock", "a~b"):
            self.assertIn("not a valid git branch name", self.refused(bad), bad)

    def test_refuses_the_base_branch(self):
        self.assertIn("base branch", self.refused("main"))
        self.git("branch", "-q", "master")
        self.assertIn("base branch", self.refused("master"))

    def test_refuses_an_existing_branch_that_is_not_the_current_one(self):
        self.git("branch", "-q", NAME)
        self.assertIn("exists already", self.refused(NAME))

    def test_a_missing_value_is_a_usage_error(self):
        p = self.herd("init", "login", "Add login", "--branch")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("needs a value", p.stderr)

    def test_worktree_required_rule_names_the_chosen_branch(self):
        (self.work / "herd.toml").write_text("[worktree]\nrequired = true\n")
        p = self.herd("init", "login", "Add login", "--branch", NAME)
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"on {NAME}", p.stderr)


class TestWorktreeInit(Base):
    def tree(self, slug):
        return self.work / ".claude" / "worktrees" / f"herd-{slug}"

    def test_the_worktree_is_on_the_chosen_branch(self):
        p = self.herd("init", "login", "Add login", "--worktree", "--branch", NAME)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(f"on branch {NAME}", p.stdout)
        path = self.tree("login")
        self.assertEqual(self.head(path), NAME)
        self.assertEqual(self.head(), "main")
        self.assertEqual((path / ".herd/tasks/login/branch").read_text().strip(), NAME)
        self.assertEqual((path / ".herd/tasks/login/base").read_text().strip(), "main")
        self.assertEqual(herd.task_branch_name(path, "login"), NAME)

    def test_worktree_default_is_unchanged(self):
        p = self.herd("init", "login", "Add login", "--worktree")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.head(self.tree("login")), "herd/login")
        self.assertFalse((self.tree("login") / ".herd/tasks/login/branch").exists())

    def test_required_rule_accepts_the_chosen_branch_in_its_worktree(self):
        (self.work / "herd.toml").write_text("[worktree]\nrequired = true\n")
        self.git(*IDENT, "add", "herd.toml")
        self.git(*IDENT, "commit", "-q", "-m", "rule")
        self.assertEqual(self.herd("init", "login", "Add login", "--worktree", "--branch", NAME).returncode, 0)
        # a second task, plain init inside a worktree that is on the chosen branch
        other = self.work.parent / "other"
        self.git("worktree", "add", "-q", "-b", "fix/login-timeout", str(other))
        self.addCleanup(subprocess.run, ["git", "worktree", "remove", "--force", str(other)], cwd=self.work,
                        capture_output=True)
        p = self.herd("init", "timeout", "Fix timeout", "--branch", "fix/login-timeout", cwd=other)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_refuses_an_invalid_or_existing_name_before_making_anything(self):
        self.git("branch", "-q", NAME)
        for bad in ("bad name", "main", NAME):
            p = self.herd("init", "login", "Add login", "--worktree", "--branch", bad)
            self.assertEqual(p.returncode, 1, bad)
            self.assertNotIn("Traceback", p.stderr)
            self.assertFalse(self.tree("login").exists(), bad)


class TestPr(Base):
    def prepare(self, worktree):
        args = ("init", "login", "Add login", "--quick", "true", "--branch", NAME) + (("--worktree",) if worktree else ())
        self.assertEqual(self.herd(*args).returncode, 0)
        cwd = self.work / ".claude/worktrees/herd-login" if worktree else self.work
        p = self.herd("verify", cwd=cwd)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.git(*IDENT, "commit", "-q", "--allow-empty", "-m", "work", cwd=cwd)
        return cwd

    def check_pr(self, worktree):
        cwd = self.prepare(worktree)
        p = self.herd("pr", "--yes", cwd=cwd)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(self.pushed(NAME))
        self.assertFalse(self.pushed("herd/login"))
        create = next(c for c in self.calls() if c[:2] == ["pr", "create"])
        self.assertEqual(create[create.index("--head") + 1], NAME)
        self.assertEqual(create[create.index("--base") + 1], "main")

    def test_plain_task_pushes_and_names_the_chosen_branch(self):
        self.check_pr(worktree=False)

    def test_worktree_task_pushes_and_names_the_chosen_branch(self):
        self.check_pr(worktree=True)

    def test_refuses_another_branch(self):
        cwd = self.prepare(False)
        self.git("switch", "-q", "-c", "elsewhere", cwd=cwd)
        p = self.herd("pr", "--yes", cwd=cwd)
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"only the task's branch {NAME}", p.stderr)
        self.assertEqual(self.calls(), [])

    def test_a_task_cut_from_an_unpushed_chosen_branch_keeps_its_base(self):
        self.prepare(False)  # task `login` on NAME, base main, nothing pushed
        self.assertEqual(herd._pr_base(self.work, NAME), "main")


if __name__ == "__main__":
    unittest.main()
