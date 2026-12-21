"""Issue #301: `herd init` takes the route `herd triage` suggests, `--standard` is the only override, and
`herd reopen --standard` turns a fix task into a standard task in place."""
import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_fix_route import FAIL, TASK, FixBase
from tests.test_harness_rules import git
from tests.test_herd_cli import run_herd

ROOT = Path(herd.__file__).resolve().parents[2]
FIX_LINE = "route: fix (from triage: code in the repository and no floor rule matched)"


class Auto(FixBase):
    def init(self, *args, goal="Fix f"):
        p = self.cli("init", "t1", goal, *args)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def start(self):
        return json.loads((self.root / ".herd/tasks/t1/start.json").read_text())

    def decisions(self):
        return [n["text"] for n in herd.load_notes(self.root, "t1") if n["kind"] == "decision"]

    def route(self):
        return herd.load_task(self.root, "t1").get("route", "standard")


class AutoInit(Auto):
    def test_code_in_the_repository_gives_a_fix_task_on_haiku(self):
        out = self.init()
        self.assertIn(FIX_LINE, out.splitlines())
        self.assertIn("reopen --standard t1", out)
        self.assertEqual(self.route(), "fix")
        task = herd.load_task(self.root, "t1")
        self.assertEqual([(c["id"], c["check"]) for c in task["criteria"]], [("C1", "")])
        self.assertEqual(herd.validate_task(task), [])
        self.assertEqual(self.start()["models"], {"design": "haiku", "build": "haiku"})
        self.assertIn("Models: design haiku, build haiku (fix route)", self.cli("status").stdout)
        self.assertEqual(self.decisions(), [])

    def test_the_words_of_the_request_are_not_read(self):
        out = self.init("--request", "Design a brand new large feature from scratch",
                        goal="Build a new product")
        self.assertIn(FIX_LINE, out.splitlines())

    def test_a_floor_rule_in_the_request_gives_standard(self):
        out = self.init("--request", "Fix auth/session.py")
        self.assertIn("route: standard (a floor rule matched: auth/**)", out.splitlines())
        self.assertEqual(self.route(), "standard")
        self.assertEqual(self.start()["models"], {"design": "sonnet", "build": "haiku"})

    def test_a_broken_floor_table_gives_standard(self):
        (self.root / "herd.toml").write_text("[floor]\nhigh = 3\n")
        self.assertIn("route: standard (herd_toml: check herd.toml)", self.init().splitlines())
        self.assertEqual(self.route(), "standard")

    def test_standard_overrides_and_records_a_decision(self):
        out = self.init("--standard")
        self.assertIn("route: standard (--standard; triage suggested fix: code in the repository and no floor rule "
                      "matched)", out.splitlines())
        self.assertEqual(self.route(), "standard")
        self.assertEqual(self.start()["models"], {"design": "sonnet", "build": "haiku"})
        self.assertEqual(len(self.decisions()), 1)
        self.assertIn("--standard", self.decisions()[0])
        self.assertIn("fix", self.decisions()[0])

    def test_standard_where_triage_agrees_records_nothing(self):
        out = self.init("--standard", "--request", "Fix auth/session.py")
        self.assertIn("route: standard (a floor rule matched: auth/**)", out.splitlines())
        self.assertEqual(self.decisions(), [])

    def test_the_flag_may_come_first(self):
        p = self.cli("init", "--standard", "t1", "Fix f")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.route(), "standard")

    def test_explicit_fix_keeps_working(self):
        out = self.init("--fix", FAIL)
        self.assertIn("route: fix (--fix)", out.splitlines())
        self.assertEqual(herd.load_task(self.root, "t1")["criteria"][0]["check"], FAIL)

    def test_quick_is_not_routed(self):
        out = self.init("--quick", FAIL)
        self.assertNotIn("route:", out)
        self.assertEqual(self.route(), "quick")

    def test_a_worktree_task_is_routed_too(self):
        p = self.cli("init", "t1", "Fix f", "--worktree")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(FIX_LINE, p.stdout.splitlines())
        tree = self.root / herd.WORKTREES / "herd-t1"
        self.assertEqual(herd.load_task(tree, "t1")["route"], "fix")

    def test_editing_the_route_line_does_not_leave_the_fix_route(self):
        self.init()
        path = self.root / ".herd/tasks/t1/task.toml"
        for text in (TASK.replace('route = "fix"\n', ""), TASK.replace('"fix"', '"standard"', 1),
                     TASK.replace('"fix"', '"quick"', 1)):
            path.write_text(text)
            self.assertEqual(self.route(), "fix")


class NoCode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def repo(self):
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "init")

    def test_no_tracked_code_gives_standard(self):
        self.repo()
        (self.root / "untracked.py").write_text("x = 1\n")
        p = run_herd(self.root, "init", "t1", "Fix f")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("route: standard (no code in the repository to fix)", p.stdout.splitlines())

    def test_a_folder_without_git_gives_standard(self):
        p = run_herd(self.root, "init", "t1", "Fix f")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("route: standard (no code in the repository to fix)", p.stdout.splitlines())

    def test_the_route_matches_a_separate_count_of_tracked_code(self):
        """Recount: random repositories; fix exactly when a tracked .py file sits outside tests/."""
        rng = random.Random(301)
        pool = ["a.py", "src/b.py", "tests/test_c.py", "README.md", "d.toml", "docs/e.md", "pkg/f.py"]
        for n in range(8):
            with self.subTest(n=n):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.repo()
                files = rng.sample(pool, rng.randint(1, 3))
                for f in files:
                    (self.root / f).parent.mkdir(parents=True, exist_ok=True)
                    (self.root / f).write_text("# x\n")
                git(self.root, "add", "-A")
                git(self.root, "commit", "-q", "-m", "files")
                want = "fix" if any(f.endswith(".py") and not f.startswith("tests/") for f in files) else "standard"
                out = run_herd(self.root, "init", "t1", "Do it").stdout
                self.assertIn(f"route: {want} (", out, files)
                self.assertEqual(herd.load_task(self.root, "t1").get("route", "standard"), want, files)


class Reopen(Auto):
    def test_the_diff_limit_refusal_names_the_command_and_reopen_lifts_it(self):
        self.fix()
        herd.verify(self.root, "t1")
        self.grow(6, 1)
        herd.verify(self.root, "t1")
        self.assertIn("reopen --standard t1", " ".join(self.fix_problems()))
        d = self.root / ".herd/tasks/t1"
        criteria = herd.load_task(self.root, "t1")["criteria"]
        kept = {f: (d / f).read_bytes() for f in ("red.json", "frozen.json", "evidence.json")}
        p = self.cli("reopen", "--standard", "t1")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.route(), "standard")
        self.assertEqual(herd.load_task(self.root, "t1")["criteria"], criteria)
        self.assertEqual({f: (d / f).read_bytes() for f in kept}, kept)
        ev = herd.verify(self.root, "t1")
        self.assertEqual(ev["route"], "standard")
        self.assertEqual(self.fix_problems(), [])
        self.assertFalse([w for w in ev["warnings"] if "fix route" in w])
        self.assertFalse([x for x in herd.problems(self.root, "t1") if "red first" in x])
        # the design already made for the red run stands: no second design after the code
        self.assertEqual(self.start()["models"], {"design": "haiku", "build": "haiku"})
        self.assertTrue(any("reopen --standard" in t for t in self.decisions()))

    def test_before_red_the_standard_models_apply(self):
        self.init()
        p = self.cli("reopen", "t1", "--standard")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.start()["models"], {"design": "sonnet", "build": "haiku"})
        self.assertIn("Models: design sonnet, build haiku (converted from the fix route)",
                      self.cli("status").stdout)

    def test_an_unknown_size_is_lifted_too(self):
        self.assertIn("reopen --standard t1", " ".join(herd._fix_problems(self.root, "t1", {"fix_size": None})))

    def test_plain_reopen_keeps_the_fix_route(self):
        self.init()
        self.assertEqual(self.cli("reopen", "t1").returncode, 0)
        self.assertEqual(self.route(), "fix")


class BadInput(Auto):
    def refused(self, *args):
        before = self.snapshot()
        p = self.cli(*args)
        self.assertEqual(p.returncode, 1, (args, p.stdout))
        self.assertTrue(p.stderr.startswith("herd: "), p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertEqual(self.snapshot(), before, args)
        return p.stderr

    def snapshot(self):
        return {str(f): f.read_bytes() for f in sorted((self.root / ".herd").rglob("*")) if f.is_file()}

    def test_standard_contradicts_fix_and_quick(self):
        for flag in ("--fix", "--quick"):
            self.assertIn("--standard", self.refused("init", "t1", "Fix f", "--standard", flag, FAIL))
        self.assertFalse((self.root / ".herd/tasks/t1").exists())

    def test_reopen_standard_refuses_what_is_not_a_fix_task(self):
        self.refused("reopen", "--standard", "nope")
        self.refused("reopen", "--standard")
        self.init("--standard")
        self.assertIn("not a fix task", self.refused("reopen", "--standard", "t1"))

    def test_reopen_standard_refuses_a_quick_a_cancelled_and_a_converted_task(self):
        self.init("--quick", FAIL)
        self.assertIn("not a fix task", self.refused("reopen", "--standard", "t1"))
        herd.cancel_task(self.root, "t1", "x")
        self.assertIn("cancelled", self.refused("reopen", "--standard", "t1"))

    def test_converting_twice_is_refused(self):
        self.init()
        self.assertEqual(self.cli("reopen", "--standard", "t1").returncode, 0)
        self.assertIn("not a fix task", self.refused("reopen", "--standard", "t1"))

    def test_a_broken_task_or_start_file_is_refused_and_left_alone(self):
        self.init()
        d = self.root / ".herd/tasks/t1"
        good = (d / "task.toml").read_text()
        (d / "task.toml").write_text("goal = ")
        self.refused("reopen", "--standard", "t1")
        (d / "task.toml").write_text(good)
        (d / "start.json").write_text("{")
        self.refused("reopen", "--standard", "t1")


class Docs(unittest.TestCase):
    def test_the_run_skill_names_only_the_override_and_the_way_out(self):
        skill = (ROOT / "plugin/skills/run/SKILL.md").read_text()
        fix = (ROOT / "plugin/skills/run/fix.md").read_text()
        self.assertIn("--standard", skill)
        self.assertIn("reopen --standard", skill)
        for text in (skill, fix):
            self.assertNotIn('--fix "<check>"', text)
            self.assertNotIn("herd cancel <slug>`, then `herd init <slug>-std", text)
        self.assertIn("reopen --standard", fix)

    def test_the_changelog_says_why(self):
        entry = (ROOT / "CHANGELOG.md").read_text().split("## 0.19.0", 1)[1].split("\n## ", 1)[0]
        self.assertIn("#301", entry)
        self.assertIn("reopen --standard", entry)


if __name__ == "__main__":
    unittest.main()
