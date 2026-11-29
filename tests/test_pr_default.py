"""The evidence PR is on by default and skips with one line where there can be none (issue #202)."""
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.pr_probe import PR_URL, Repo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin" / "scripts"))
import herd  # noqa: E402

SILENCE = " (set [pr] open = false to silence this)"
NO_REMOTE = "no pull request: this repository has no GitHub remote" + SILENCE
NO_GH = "no pull request: the GitHub CLI `gh` is not on PATH" + SILENCE
DEFAULTS = (None, "", "[floor]\nhigh = []\n", "[pr]\n")  # no file, empty file, no [pr], [pr] without `open`


def wanted(toml):
    with tempfile.TemporaryDirectory() as d:
        if toml is not None:
            (Path(d) / "herd.toml").write_text(toml)
        return herd.pr_wanted(d)


class Case(unittest.TestCase):
    def skipped(self, repo, line, *flags):
        p = repo.herd("pr", "t", *flags)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, line + "\n", ""))
        self.assertEqual((repo.pushed(), repo.gh_calls()), (False, []))
        self.assertFalse((repo.work / ".herd/tasks/t/pr").exists())

    def opened(self, repo, *flags):
        p = repo.herd("pr", "t", *flags)
        self.assertEqual((p.returncode, p.stdout), (0, PR_URL + "\n"), p.stderr)
        self.assertTrue(repo.pushed())
        self.assertEqual(sum(c.startswith("pr create") for c in repo.gh_calls()), 1)

    def refused(self, repo, *words, flags=()):
        p = repo.herd("pr", "t", *flags)
        self.assertNotIn(p.returncode, (0, 126, 127), p.stdout)
        self.assertNotIn("Traceback", p.stderr)
        self.assertNotIn("no pull request:", p.stdout)
        for word in words:
            self.assertIn(word, p.stderr)
        self.assertFalse((repo.work / ".herd/tasks/t/pr").exists())


class TestDefault(Case):
    def test_pr_wanted_by_default(self):
        for toml in (*DEFAULTS, "[pr]\nopen = true\n"):
            self.assertIs(wanted(toml), True, toml)

    def test_open_false_turns_it_off(self):
        self.assertIs(wanted("[pr]\nopen = false\n"), False)
        repo = Repo("[pr]\nopen = false\n")
        self.refused(repo, "open = false", "--yes")
        self.assertEqual((repo.pushed(), repo.gh_calls()), (False, []))

    def test_yes_overrides_false(self):
        self.opened(Repo("[pr]\nopen = false\n"), "--yes")

    def test_no_herd_toml_opens_the_pr(self):
        self.opened(Repo())

    def test_pr_table_without_open_opens_the_pr(self):
        self.opened(Repo("[pr]\n"))


class TestSkip(Case):
    def test_no_origin(self):
        self.skipped(Repo(origin=None), NO_REMOTE)

    def test_no_gh(self):
        self.skipped(Repo(gh=False), NO_GH)

    def test_not_github_with_flags(self):
        self.skipped(Repo(origin="https://gitlab.com/o/r.git"), NO_REMOTE, "--draft", "--milestone", "M one")

    def test_neither_remote_nor_gh_says_remote(self):
        self.skipped(Repo(origin=None, gh=False), NO_REMOTE)

    def test_skip_comes_before_branch_and_tree_checks(self):
        repo = Repo(origin=None)
        repo.git("switch", "-q", "-c", "feature")
        (repo.work / "dirty.txt").write_text("x\n")
        self.skipped(repo, NO_REMOTE)

    def test_done_report_says_why(self):
        for repo, line in ((Repo(origin=None), NO_REMOTE), (Repo(gh=False), NO_GH)):
            p = repo.herd("done")
            self.assertEqual(p.returncode, 0, p.stderr)
            proven = [x for x in p.stdout.splitlines() if x.startswith("Proven:")]
            self.assertEqual(proven, [f"Proven: 1 of 1 criteria; evidence in .herd/tasks/t/evidence.md; {line}."])
            self.assertIn(line, (repo.work / ".herd/tasks/t/evidence.md").read_text())
            self.assertEqual((repo.pushed(), repo.gh_calls()), (False, []))

    def test_done_says_nothing_when_off_or_possible(self):
        for repo in (Repo("[pr]\nopen = false\n", origin=None), Repo("[pr]\nopen = true\n", origin=None), Repo()):
            p = repo.herd("done")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertNotIn("no pull request", p.stdout + p.stderr)
            self.assertNotIn("no pull request", (repo.work / ".herd/tasks/t/evidence.md").read_text())


class TestExplicit(Case):
    def test_open_true_without_remote_fails(self):
        self.refused(Repo("[pr]\nopen = true\n", origin=None), "push")

    def test_yes_without_remote_fails(self):
        self.refused(Repo(origin=None), "push", flags=("--yes",))

    def test_open_true_without_gh_fails(self):
        self.refused(Repo("[pr]\nopen = true\n", gh=False), "gh")

    def test_yes_without_gh_fails(self):
        self.refused(Repo("[pr]\nopen = false\n", gh=False), "gh", flags=("--yes",))

    def test_open_true_keeps_a_non_github_origin(self):
        self.opened(Repo("[pr]\nopen = true\n", origin="https://git.example.com/o/r.git"))


def urls(seed):
    """Origin URLs built without any project code: (url, is it on github.com)."""
    rng = random.Random(seed)
    name = lambda: "".join(rng.choice("abcxyz019") for _ in range(rng.randint(1, 8)))  # noqa: E731
    path = f"{name()}/{name()}{rng.choice(['', '.git'])}"
    good = [f"https://github.com/{path}", f"http://github.com/{path}", f"https://user@github.com/{path}",
            f"https://x:{name()}@github.com/{path}", f"git@github.com:{path}", f"github.com:{path}",
            f"ssh://git@github.com/{path}", f"ssh://git@ssh.github.com:443/{path}", f"git://github.com/{path}",
            f"https://GitHub.com/{path}"]
    bad = [f"https://gitlab.com/{path}", f"https://github.com.{name()}.example/{path}",
           f"https://not-github.com/{path}", f"https://example.com/github.com/{path}",
           f"git@{name()}.example:github.com/{path}", f"https://github.com@evil.example/{path}",
           f"/srv/github.com/{path}", f"../{path}", f"file:///github.com/{path}",
           f"ssh://git@git.{name()}.example/{path}"]
    return [(u, True) for u in good] + [(u, False) for u in bad]


class TestUrls(Case):
    def check(self, github, part=slice(None)):
        repo = Repo()
        for url in [u for u, g in urls(202) if g is github][part]:
            with self.subTest(url=url):
                repo.git("config", "remote.origin.url", url)
                p = repo.herd("pr", "t")
                self.assertEqual((p.returncode, p.stdout), (0, (PR_URL if github else NO_REMOTE) + "\n"), p.stderr)

    def test_github_forms_open(self):  # two halves: each test stays under CI's per-test limit
        self.check(True, slice(None, None, 2))

    def test_more_github_forms_open(self):
        self.check(True, slice(1, None, 2))

    def test_other_forms_skip(self):
        self.check(False)
        # nothing was pushed by any of them
        repo = Repo(origin="https://github.com.evil.example/o/r")
        self.skipped(repo, NO_REMOTE)

    def test_insteadof_alias_is_expanded(self):
        repo = Repo(origin="gh:o/r")
        repo.git("config", "url.https://github.com/.insteadOf", "gh:")
        self.opened(repo)


class TestBadConfig(Case):
    BAD = ('[pr]\nopen = "false"\n', "[pr]\nopen = 0\n", '[pr]\nopen = "true"\n', "pr = false\n", "[pr\nopen = false\n")

    def test_invalid_setting_is_off_and_refused(self):
        for toml in self.BAD:
            with self.subTest(toml=toml):
                self.assertIs(wanted(toml), False)
        repo = Repo(self.BAD[0])
        self.refused(repo, "herd.toml")
        self.assertEqual((repo.pushed(), repo.gh_calls()), (False, []))

    def test_unreadable_file_is_off(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "herd.toml").write_bytes(b"\xff\xfe[pr]")
            self.assertIs(herd.pr_wanted(d), False)
            (Path(d) / "herd.toml").unlink()
            (Path(d) / "herd.toml").mkdir()
            self.assertIs(herd.pr_wanted(d), False)

    def test_syntax_error_is_refused(self):
        self.refused(Repo().commit_toml(self.BAD[-1]), "herd.toml")

    def test_unknown_slug_and_flag_are_refused(self):
        repo = Repo(origin=None)
        for args in (("pr", "nosuch"), ("pr", "t", "--force")):
            p = repo.herd(*args)
            self.assertEqual(p.returncode != 0, True, p.stdout)
            self.assertNotIn("Traceback", p.stderr)
            self.assertNotIn("no pull request", p.stdout)


class TestCollision(Case):
    def test_open_given_twice_is_refused(self):
        repo = Repo().commit_toml("[pr]\nopen = true\nopen = false\n")
        self.refused(repo, "herd.toml")
        self.assertEqual((repo.pushed(), repo.gh_calls()), (False, []))

    def test_origin_decides_not_another_github_remote(self):
        repo = Repo(origin="https://gitlab.com/o/r.git")
        repo.git("remote", "add", "upstream", "https://github.com/o/r.git")
        self.skipped(repo, NO_REMOTE)

    def test_open_in_another_table_does_not_count(self):
        self.assertIs(wanted("[worktree]\nopen = false\n"), True)


class TestCommit(Case):
    """`herd done` asks for a commit only where a pull request is on and possible."""

    def dirty_done(self, repo):
        (repo.work / "new.txt").write_text("x\n")
        repo.herd("verify")
        return repo.herd("done")

    def test_local_only_repository_finishes_uncommitted_as_before(self):
        for repo in (Repo(origin=None), Repo(gh=False), Repo(origin="https://gitlab.com/o/r.git")):
            p = self.dirty_done(repo)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("warning: uncommitted work", p.stderr)

    def test_github_repository_by_default_needs_a_commit(self):
        p = self.dirty_done(Repo())
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("commit the work first", p.stderr)

    def test_open_true_needs_a_commit_and_false_does_not(self):
        self.assertEqual(self.dirty_done(Repo("[pr]\nopen = true\n", origin=None)).returncode, 1)
        self.assertEqual(self.dirty_done(Repo("[pr]\nopen = false\n")).returncode, 0)


def text(name):
    return (ROOT / name).read_text()


class TestSkillDocs(unittest.TestCase):
    def test_pr_reference_is_not_opt_in(self):
        pr = text("plugin/skills/run/pr.md")
        self.assertNotIn("opt-in", pr.lower())
        self.assertIn("[pr] open = false", pr)
        self.assertIn("no pull request:", pr)

    def test_run_skill_follows_the_default(self):
        skill = text("plugin/skills/run/SKILL.md")
        self.assertNotIn("[pr] open = true", skill)
        self.assertRegex(skill, r"[Uu]nless[^.]*\[pr\] open = false[^\n]*pr\.md")


class TestDocs(unittest.TestCase):
    def test_version(self):
        version = json.loads(text("plugin/.claude-plugin/plugin.json"))["version"]
        self.assertGreaterEqual(tuple(map(int, version.split("."))), (0, 16, 0))
        entry = next(e for e in text("CHANGELOG.md").split("\n## ") if e.startswith("0.16.0\n"))  # by version
        self.assertIn("Known limits", entry)
        self.assertIn("[pr] open = false", entry)

    def test_readme_settings_row(self):
        rows = [x for x in text("README.md").splitlines() if x.startswith("| `[pr]")]
        self.assertEqual(len(rows), 1)
        self.assertIn("open = false", rows[0])
        self.assertNotIn("| off |", rows[0])

    def test_how_it_works_and_prd(self):
        how = text("docs/how-it-works.md")
        self.assertNotIn("`herd pr` (opt-in)", how)
        self.assertNotIn("|opt-in| P[herd pr", how)
        self.assertIn("[pr] open = false", how)
        self.assertNotIn("opt-in `herd pr`", text("docs/PRD.md"))

    def test_docstring_and_error_no_longer_say_opt_in(self):
        self.assertNotIn("herd pr is opt-in", text("plugin/scripts/herd.py"))


class TestRequirements(unittest.TestCase):
    def test_quickstart_states_the_requirements_on_their_own_line(self):
        quick = text("README.md").split("## Quickstart")[1].split("\n## ")[0]
        found = [x for x in quick.split("\n\n") if "git repository" in x]  # its own paragraph, so it renders alone
        self.assertEqual(len(found), 1)
        self.assertEqual(len(found[0].strip().splitlines()), 1, found[0])
        for s in ("git repository", "for the pull request", "GitHub remote", "`gh`"):
            self.assertIn(s, found[0])


class TestInitOutsideGit(unittest.TestCase):
    def test_init_refuses_with_one_line_and_creates_nothing(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        for flags in ((), ("--worktree",), ("--quick", "python3 -m unittest")):
            with self.subTest(flags=flags), tempfile.TemporaryDirectory() as d:
                p = subprocess.run([sys.executable, str(ROOT / "plugin/scripts/herd.py"), "init", "t", "g", *flags],
                                   cwd=d, env=env, capture_output=True, text=True)
                self.assertEqual((p.returncode, p.stdout), (1, ""), p.stderr)
                self.assertEqual(len(p.stderr.splitlines()), 1, p.stderr)
                self.assertIn("not a git repository", p.stderr)
                self.assertIn("run `git init` first", p.stderr)
                self.assertEqual(os.listdir(d), [])


if __name__ == "__main__":
    unittest.main()
