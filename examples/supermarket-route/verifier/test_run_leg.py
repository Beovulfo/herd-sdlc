import contextlib
import glob
import io
import json
import os
import random
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_leg as rl  # noqa: E402


def run_main(argv, env, scan_dirs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = rl.run(argv, env=env, scan_dirs=scan_dirs)
    return code, out.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.tmp = Path(self._t.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.tmpdir = self.tmp / "tmpdir"
        self.tmpdir.mkdir()
        self.fake_bin = self.fake_python(self.tmp / "fakepy", "True")
        self.env = {"HOME": str(self.home), "TMPDIR": str(self.tmpdir),
                    "PATH": f"{self.fake_bin}{os.pathsep}{os.environ['PATH']}"}
        self.prompt = self.tmp / "prompt.md"
        self.prompt.write_text("Build a thing.\n\"quoted\" $x `y`\n")

    @staticmethod
    def fake_python(prefix, answer):
        """A bin/ folder whose python3 answers the 3.11 question with `answer`."""
        b = Path(prefix) / "bin"
        b.mkdir(parents=True)
        (b / "python3").write_text(f"#!/bin/sh\necho {answer}\n")
        (b / "python3").chmod(0o755)
        return b

    def args(self, *extra, name="leg"):
        return ["--name", name, "--runs", "3", "--model", "claude-haiku-5-5", "--prompt", str(self.prompt), *extra]


class TestSettings(Base):
    def test_shape_and_denied_paths(self):
        root = self.tmpdir / "herd-bench" / "leg"
        (self.tmpdir / "herd-bench" / "older-leg").mkdir(parents=True)
        s = rl.build_settings(root, 3, 2)
        self.assertEqual(s["sandbox"]["enabled"], True)
        self.assertEqual(s["sandbox"]["autoAllowBashIfSandboxed"], True)
        self.assertEqual(s["sandbox"]["allowUnsandboxedCommands"], False)
        deny = s["sandbox"]["filesystem"]["denyRead"]
        older = str(root.parent / "older-leg")
        run1, run3, run2 = (str(root / f"run-{i}") for i in (1, 3, 2))
        self.assertEqual(deny[0], "~/")
        logs = [f"{r}{x}" for r in (run1, run3) for x in (".jsonl", ".err")]
        self.assertEqual(sorted(deny[1:]), sorted([older, run1, run3, *logs]))
        self.assertNotIn(run2, deny)
        self.assertNotIn(str(root), deny)
        perms = s["permissions"]["deny"]
        for d in deny[1:]:
            self.assertIn("Read(/" + d + "/**)", perms)  # "//" then the path without its leading slash
        self.assertIn("Read(~/**)", perms)
        self.assertIn("WebFetch", perms)
        self.assertIn("WebSearch", perms)
        self.assertEqual(set(s), {"sandbox", "permissions"})
        fs = s["sandbox"]["filesystem"]
        self.assertEqual(fs["allowWrite"], [os.path.realpath(tempfile.gettempdir())])
        own = [str(root / "run-2" / x) for x in ("plugin", "settings.json", "py", "venv", "gitconfig")]
        self.assertEqual(sorted(fs["denyWrite"]), sorted([*deny[1:], *own, f"{run2}.jsonl", f"{run2}.err"]))
        self.assertNotIn(str(root / "run-2" / "work"), fs["denyWrite"])

    def test_root_parent_is_created_lazily_so_siblings_are_listed_when_present(self):
        root = self.tmpdir / "herd-bench" / "leg"
        s = rl.build_settings(root, 1, 1)
        self.assertEqual(s["sandbox"]["filesystem"]["denyRead"], ["~/"])


class TestRefusals(Base):
    def test_root_inside_home_is_refused(self):
        code, out = run_main(self.args("--root", str(self.home / "bench")), self.env, [])
        self.assertEqual(code, 2)
        self.assertIn("HOME", out)
        self.assertFalse((self.home / "bench").exists())

    def test_existing_root_is_refused(self):
        root = self.tmpdir / "there"
        root.mkdir()
        code, _ = run_main(self.args("--root", str(root)), self.env, [])
        self.assertEqual(code, 2)

    def test_preflight_refuses_and_lists_planted_file(self):
        planted = self.tmpdir / "old" / "verify_general.py"
        planted.parent.mkdir()
        planted.write_text("x")
        code, out = run_main(self.args("--dry-run"), self.env, [str(self.tmpdir)])
        self.assertEqual(code, 2)
        self.assertIn(str(planted), out)
        self.assertFalse((self.tmpdir / "herd-bench").exists())

    def test_preflight_accepts_a_file_inside_a_denied_sibling(self):
        planted = self.tmpdir / "herd-bench" / "older-leg" / "probe6.py"
        planted.parent.mkdir(parents=True)
        planted.write_text("x")
        code, out = run_main(self.args("--dry-run"), self.env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)


class RuleOffTests(Base):
    """Issue #241: --rule-off GROUP puts the benchmark switch into each run's environment."""
    GROUPS = subprocess.run([sys.executable, str(HERE.parents[2] / "plugin" / "scripts" / "herd.py"), "rules", "--names"],
                            capture_output=True, text=True).stdout.split()

    def test_known_group_reaches_the_run_environment(self):
        self.assertTrue(self.GROUPS)
        for group in self.GROUPS:
            ns = rl.parse(self.args("--rule-off", group))
            env = rl.run_env(self.tmp / "run-1", {**self.env, **rl.rule_off_env(ns)})
            self.assertEqual((env["HERD_BENCH_RUN"], env["HERD_BENCH_RULES_OFF"]), ("1", group))

    def test_without_the_flag_the_environment_has_no_switch(self):
        env = rl.run_env(self.tmp / "run-1", {**self.env, **rl.rule_off_env(rl.parse(self.args()))})
        self.assertNotIn("HERD_BENCH_RUN", env)
        self.assertNotIn("HERD_BENCH_RULES_OFF", env)

    def test_unknown_group_is_refused_before_anything_is_created(self):
        code, out = run_main(self.args("--rule-off", "nope", "--dry-run"), self.env, [])
        self.assertEqual(code, 2)
        self.assertIn("nope", out)
        self.assertNotIn("Traceback", out)

    def test_two_different_groups_are_refused(self):
        a, b = self.GROUPS[:2]
        code, out = run_main(self.args("--rule-off", a, "--rule-off", b, "--dry-run"), self.env, [])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", out)

    def test_known_group_dry_run_passes(self):
        code, out = run_main(self.args("--rule-off", self.GROUPS[0], "--dry-run"), self.env, [])
        self.assertEqual(code, 0, out)


class TestDryRun(Base):
    def test_commit_with_subprocess_environment_scrubbed(self):
        code, out = run_main(self.args("--dry-run"), self.env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)
        work = self.tmpdir / "herd-bench" / "leg" / "run-1" / "work"
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmpdir / "missing"), "GIT_CONFIG_NOSYSTEM": "1"}
        result = subprocess.run(["git", "commit", "--allow-empty", "-m", "probe"], cwd=work, env=env,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(subprocess.check_output(["git", "log", "-1", "--format=%an <%ae>"], cwd=work,
                                                 env=env, text=True).strip(), "bench <bench@example.com>")

    def test_old_layout_tag_is_archived_from_the_root(self):
        old = "685d69a"  # 0.12.1: the plugin sat at the repository root
        if not rl.tag_exists(old):
            self.skipTest("the 0.12.1 commit is not in this clone")
        code, out = run_main(self.args("--dry-run", "--herd-tag", old), self.env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)
        plugin = self.tmpdir / "herd-bench" / "leg" / "run-1" / "plugin"
        self.assertTrue((plugin / "scripts" / "herd.py").is_file())
        self.assertTrue((plugin / ".claude-plugin" / "plugin.json").is_file())
        self.assertFalse((plugin / "examples").exists())

    def test_dry_run_writes_everything_and_starts_nothing(self):
        with mock.patch.object(rl, "start", side_effect=AssertionError("started")):
            code, out = run_main(self.args("--dry-run", "--herd-tag", "HEAD", "--budget", "7"),
                                 self.env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)
        root = self.tmpdir / "herd-bench" / "leg"
        for i in (1, 2, 3):
            r = root / f"run-{i}"
            self.assertTrue((r / "xdg").is_dir())
            self.assertIn("bench@example.com", (r / "gitconfig").read_text())
            exclude = r / "work" / ".git" / "info" / "exclude"
            self.assertIn(".herd/", exclude.read_text().splitlines())
            self.assertTrue((r / "plugin" / "scripts" / "herd.py").is_file())
            self.assertFalse((r / "plugin" / "examples").exists())
            self.assertFalse((r / "plugin" / "tests").exists())
            self.assertFalse((r / "plugin" / "docs").exists())
            log = subprocess.run(["git", "-C", str(r / "work"), "log", "--oneline"],
                                 capture_output=True, text=True, env={**os.environ, "GIT_CONFIG_GLOBAL": str(r / "gitconfig")})
            self.assertEqual(len(log.stdout.splitlines()), 1, log.stderr)
            s = json.loads((r / "settings.json").read_text())
            self.assertEqual(len([d for d in s["sandbox"]["filesystem"]["denyRead"] if "/run-" in d]), 6)
        self.assertIn("--setting-sources project", out)
        self.assertIn("--max-budget-usd 7", out)
        self.assertIn("--permission-mode dontAsk", out)
        self.assertIn(str(root / "run-2" / "plugin"), out)
        self.assertIn("\"type\":\"result\"", out)

    def test_command_carries_the_prompt_verbatim_and_no_plugin_without_a_tag(self):
        ns = rl.parse(self.args())
        cmd = rl.build_command(ns, self.prompt.read_text(), self.tmpdir / "r" / "run-1")
        self.assertEqual(cmd[:3], ["claude", "-p", self.prompt.read_text()])
        self.assertNotIn("--plugin-dir", cmd)
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1], "Bash,Read,Write,Edit,MultiEdit,Glob,Grep,Agent,Skill")


class TestAttacks(Base):
    def test_bad_input_missing_prompt_and_bad_counts(self):
        for extra in (["--prompt", str(self.tmp / "absent.md")],):
            a = self.args()
            a[a.index("--prompt") + 1] = extra[1]
            code, out = run_main(a, self.env, [])
            self.assertEqual(code, 2)
            self.assertNotIn("Traceback", out)
        for runs in ("0", "-1"):
            a = self.args()
            a[a.index("--runs") + 1] = runs
            self.assertEqual(run_main(a, self.env, [])[0], 2)
        self.assertEqual(run_main(self.args("--herd-tag", "no-such-tag-xyz"), self.env, [])[0], 2)
        self.assertFalse((self.tmpdir / "herd-bench").exists())

    def test_collision_same_name_twice_is_refused(self):
        self.assertEqual(run_main(self.args("--dry-run"), self.env, [])[0], 0)
        self.assertEqual(run_main(self.args("--dry-run"), self.env, [])[0], 2)

    def test_one_bad_part_unreadable_dir_does_not_stop_preflight(self):
        bad = self.tmpdir / "locked"
        bad.mkdir()
        (bad / "x").write_text("x")
        bad.chmod(0)
        self.addCleanup(bad.chmod, 0o755)
        self.assertEqual(run_main(self.args("--dry-run"), self.env, [str(self.tmpdir)])[0], 0)

    def test_recount_preflight_equals_plain_find(self):
        import random
        rng = random.Random(7)
        names = ["verify_general.py", "probe6.py", "robustness_probe.py", "other.py", "verify_general.py.bak"]
        for n in range(12):
            d = self.tmpdir / f"d{n}" / rng.choice(["a", "b"]) / rng.choice(["c", "d"])
            d.mkdir(parents=True, exist_ok=True)
            (d / rng.choice(names)).write_text("x")
        want = subprocess.run(["find", str(self.tmpdir), "(", "-name", "verify_general.py", "-o", "-name",
                               "probe6.py", "-o", "-name", "robustness_probe.py", ")", "-type", "f"],
                              capture_output=True, text=True).stdout.split()
        self.assertEqual(rl.preflight([str(self.tmpdir)], []), sorted(want))
        skip = self.tmpdir / "d3"
        got = rl.preflight([str(self.tmpdir)], [str(skip)])
        self.assertEqual(got, sorted(w for w in want if not w.startswith(str(skip) + "/")))

    def test_refusal_home_check_is_by_component(self):
        sibling = Path(str(self.home) + "-other") / "bench"
        self.assertEqual(run_main(self.args("--dry-run", "--root", str(sibling)), self.env, [])[0], 0)
        self.assertEqual(run_main(self.args("--root", str(self.home)), self.env, [])[0], 2)


class TestRepoDeny(Base):
    def test_checkout_outside_home_is_denied(self):
        root = self.tmpdir / "herd-bench" / "leg"
        with mock.patch.object(rl, "_repo_root", return_value="/opt/src/herd"):
            self.assertEqual(rl.outside_home_repo({"HOME": str(self.home)}), [os.path.realpath("/opt/src/herd")])
            self.assertEqual(rl.outside_home_repo({"HOME": "/opt"}), [])
        s = rl.build_settings(root, 1, 1, ["/opt/src/herd"])
        self.assertIn("/opt/src/herd", s["sandbox"]["filesystem"]["denyRead"])
        self.assertIn("Read(///opt/src/herd/**)".replace("///", "//"), s["permissions"]["deny"])


class TestTask(Base):
    BUS = {"bus_verify.py", "bus_probe.py", "bus_reference.py"}

    def test_task_value_as_name_or_path_resolves_to_the_same_task(self):
        for v in ("bus-transfer", "examples/bus-transfer", "examples/bus-transfer/", "./examples/bus-transfer",
                  str(rl.EXAMPLES / "bus-transfer"), str(rl.EXAMPLES / "bus-transfer") + "/"):
            self.assertEqual(rl.resolve_task(v), "bus-transfer", v)
        self.assertEqual(rl.resolve_task("supermarket-route"), "supermarket-route")

    def test_unknown_task_is_refused_with_the_known_names(self):
        for v in ("nope", "examples/nope", "", "../bus-transfer-x"):
            with self.assertRaises(ValueError) as cm:
                rl.resolve_task(v)
            self.assertIn("bus-transfer", str(cm.exception))
            self.assertIn("supermarket-route", str(cm.exception))
        code, out = run_main(["--name", "leg", "--runs", "1", "--model", "m", "--task", "nope"], self.env, [])
        self.assertEqual(code, 2)
        self.assertIn("unknown task", out)

    def test_task_supplies_the_prompt_and_an_explicit_prompt_wins(self):
        want = (rl.EXAMPLES / "bus-transfer" / "prompt.md").read_text()
        for task in ("bus-transfer", "examples/bus-transfer/"):
            code, out = run_main(["--name", "leg", "--runs", "1", "--model", "m", "--task", task, "--dry-run"],
                                 self.env, [str(self.tmpdir)])
            self.assertEqual(code, 0, out)
            self.assertIn(shlex.quote(want), out)
            shutil.rmtree(self.tmpdir / "herd-bench")
        code, out = run_main(self.args("--task", "bus-transfer", "--dry-run"), self.env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)
        self.assertIn(shlex.quote(self.prompt.read_text()), out)
        self.assertNotIn(shlex.quote(want), out)

    def test_hidden_names_of_both_tasks_are_refused_for_either_task(self):
        for task in ("bus-transfer", "supermarket-route"):
            for name in sorted(self.BUS | {"verify_general.py", "robustness_probe.py", "probe6.py"}):
                planted = self.tmpdir / "old" / name
                planted.parent.mkdir(exist_ok=True)
                planted.write_text("x")
                code, out = run_main(self.args("--task", task, "--dry-run"), self.env, [str(self.tmpdir)])
                self.assertEqual(code, 2, (task, name))
                self.assertIn(str(planted), out)
                planted.unlink()

    def test_hidden_names_table_covers_every_task_folder(self):
        self.assertTrue(self.BUS <= rl.HIDDEN["bus-transfer"])
        self.assertEqual(set(rl.HIDDEN), {p.name for p in rl.EXAMPLES.iterdir() if (p / "verifier").is_dir()})
        self.assertEqual(rl.PLANTED_NAMES, set().union(*rl.HIDDEN.values()))

    def test_supermarket_still_requires_a_prompt_or_a_task(self):
        code, out = run_main(["--name", "leg", "--runs", "1", "--model", "m"], self.env, [])
        self.assertEqual(code, 2)
        self.assertIn("--prompt or --task", out)


class TestHiddenBus(Base):
    def test_Hidden_bus_test_file_is_in_the_bus_table(self):
        self.assertIn("test_bus_verify.py", rl.HIDDEN["bus-transfer"])
        self.assertIn("test_bus_verify.py", rl.PLANTED_NAMES)

    def test_Hidden_stray_copy_of_the_bus_test_file_in_the_temp_folder_is_refused(self):
        planted = self.tmpdir / "stray" / "test_bus_verify.py"
        planted.parent.mkdir()
        planted.write_text("x")
        for task in ("bus-transfer", "supermarket-route"):
            code, out = run_main(self.args("--task", task, "--dry-run"), self.env, [str(self.tmpdir)])
            self.assertEqual(code, 2, (task, out))
            self.assertIn("refused: the hidden verifier or a probe is readable by a run", out)
            self.assertIn(str(planted), out)
        self.assertFalse((self.tmpdir / "herd-bench").exists())

    def test_Hidden_refusal_of_every_bus_name_matches_a_plain_find(self):
        names = sorted({"bus_verify.py", "bus_probe.py", "bus_reference.py", "test_bus_verify.py"})
        for name in names:
            (self.tmpdir / "copies" / name.replace(".py", "")).mkdir(parents=True)
            (self.tmpdir / "copies" / name.replace(".py", "") / name).write_text("x")
        (self.tmpdir / "copies" / "other.py").write_text("x")
        want = subprocess.run(["find", str(self.tmpdir), "-type", "f", "(", *sum(([ "-name", n, "-o"] for n in names), [])[:-1], ")"],
                              capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(rl.preflight([str(self.tmpdir)], []), sorted(want))
        self.assertEqual(len(want), len(names))


class RepoBase(Base):
    """A fixture repository task in a temporary examples/ folder, with its snapshot in the default cache."""
    TASK = "fixture-repo"
    PROMPT = b"Fix the bug.\r\n\r\n  \"quoted\" $x `y` \xc3\xa9\r\nno newline at the end"

    def setUp(self):
        super().setUp()
        self.examples = self.home / "checkout" / "examples"
        self.task_dir = self.examples / self.TASK
        (self.task_dir / "verifier").mkdir(parents=True)
        (self.task_dir / "verifier" / "test_fixture_hidden.py").write_text("hidden\n")
        (self.task_dir / "prompt-demo.md").write_bytes(self.PROMPT)
        for patch in (mock.patch.object(rl, "EXAMPLES", self.examples),
                      mock.patch.object(rl, "HIDDEN", {**rl.HIDDEN, self.TASK: {"test_fixture_hidden.py"}}),
                      mock.patch.object(rl, "PLANTED_NAMES", rl.PLANTED_NAMES | {"test_fixture_hidden.py"})):
            patch.start()
            self.addCleanup(patch.stop)
        self.upstream = self.tmp / "upstream"
        self.upstream.mkdir()
        self.git(self.upstream, "init", "-q")
        self.base = self.commit({"src/app.py": "print('bug')\n", "README": "r\n", ".gitignore": "*.log\n",
                                 "kept.log": "tracked although ignored\n", "tests/t.py": "t\n",
                                 ".gitattributes": "tests export-ignore\n"}, "base")
        self.future = self.commit({"src/app.py": "print('the future fix')\n"}, "the future fix")
        self.cache = self.home / ".cache" / "herd-bench"
        self.snapshot("demo")
        self.instances([self.entry("demo")])

    def git(self, cwd, *args, **kw):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, env=env,
                              check=True, capture_output=True, text=True, **kw).stdout.strip()

    def commit(self, files, message):
        for name, text in files.items():
            path = self.upstream / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git(self.upstream, "add", "-A", "-f")
        self.git(self.upstream, "commit", "-q", "-m", message)
        return self.git(self.upstream, "rev-parse", "HEAD")

    def snapshot(self, instance, *clone_args, cache=None):
        dest = (cache or self.cache) / self.TASK / instance
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.git(self.tmp, "clone", "-q", "--no-local", *clone_args, str(self.upstream), str(dest))
        return dest

    def entry(self, instance, **over):
        return {"id": instance, "repo": "https://example.com/org/repo.git", "base_commit": self.base,
                "prompt": "prompt-demo.md", **over}

    def instances(self, value):
        text = value if isinstance(value, str) else json.dumps(value)
        (self.task_dir / "instances.json").write_text(text)

    def leg(self, instance="demo", *extra, name="leg", env=None):
        argv = ["--name", name, "--runs", "2", "--model", "claude-haiku-5-5", "--task", self.TASK, "--dry-run", *extra]
        if instance is not None:
            argv += ["--instance", instance]
        return run_main(argv, env or self.env, [str(self.tmpdir)])

    def work(self, i=1, name="leg"):
        return self.tmpdir / "herd-bench" / name / f"run-{i}" / "work"

    def assert_refused(self, result, *needles):
        code, out = result
        self.assertEqual(code, 2, out)
        self.assertIn("refused", out)
        self.assertNotIn("Traceback", out)
        for needle in needles:
            self.assertIn(needle, out)
        self.assertFalse((self.tmpdir / "herd-bench" / "leg").exists(), out)

    def assert_baseline(self, work, commit):
        """work/ is the tree of `commit` as one local commit: no remote, no upstream history, nothing changed."""
        self.assertEqual(self.git(work, "rev-list", "--all", "--count"), "1")
        self.assertEqual(self.git(work, "remote"), "")
        self.assertEqual(self.git(work, "rev-parse", "HEAD^{tree}"), self.git(self.upstream, "rev-parse", f"{commit}^{{tree}}"))
        self.assertEqual(self.git(work, "status", "--porcelain"), "")
        everything = self.git(work, "cat-file", "--batch-all-objects", "--batch-check")
        commits = [line.split()[0] for line in everything.splitlines() if line.split()[1] == "commit"]
        self.assertEqual(commits, [self.git(work, "rev-parse", "HEAD")])


class TestRepoTask(RepoBase):
    def test_snapshot_becomes_one_commit_with_no_remote_and_no_history(self):
        code, out = self.leg()
        self.assertEqual(code, 0, out)
        for i in (1, 2):
            work = self.work(i)
            self.assert_baseline(work, self.base)
            self.assertEqual((work / "src" / "app.py").read_text(), "print('bug')\n")
            self.assertTrue((work / "kept.log").is_file())
            self.assertTrue((work / "tests" / "t.py").is_file())
            self.assertNotIn(self.future, self.git(work, "log", "--all", "--format=%H %B"))
            for sha in (self.base, self.future):
                with self.assertRaises(subprocess.CalledProcessError):
                    self.git(work, "cat-file", "-e", sha)
            for leftover in ("FETCH_HEAD", "shallow", "objects/info/alternates"):
                self.assertFalse((work / ".git" / leftover).exists(), leftover)

    def test_prompt_verbatim(self):
        seen = []
        real = rl.build_command
        with mock.patch.object(rl, "build_command", side_effect=lambda ns, p, d: seen.append(p) or real(ns, p, d)):
            code, out = self.leg()
        self.assertEqual(code, 0, out)
        self.assertEqual([p.encode("utf-8") for p in seen], [self.PROMPT, self.PROMPT])

    def test_explicit_prompt_still_wins(self):
        code, out = self.leg("demo", "--prompt", str(self.prompt))
        self.assertEqual(code, 0, out)
        self.assertIn(shlex.quote(self.prompt.read_text()), out)

    def test_cache_path_comes_from_the_environment(self):
        other = self.home / "elsewhere"
        self.snapshot("demo", cache=other)
        shutil.rmtree(self.cache)
        code, out = self.leg(env={**self.env, "HERD_BENCH_CACHE": str(other)})
        self.assertEqual(code, 0, out)
        self.assert_baseline(self.work(), self.base)

    def test_hidden_refused(self):
        outside = self.tmp / "readable-cache"
        self.snapshot("demo", cache=outside)
        self.assert_refused(self.leg(env={**self.env, "HERD_BENCH_CACHE": str(outside)}), str(outside), "read")
        # A cache path under HOME that is really a link to a readable folder.
        link = self.home / "linked-cache"
        link.symlink_to(outside)
        self.assert_refused(self.leg(env={**self.env, "HERD_BENCH_CACHE": str(link)}), str(outside))
        # One snapshot, or only its objects, linked out of a hidden cache.
        for part in ("", ".git/objects"):
            shutil.rmtree(self.cache)
            dest = self.snapshot("demo")
            moved = self.tmp / f"moved{len(part)}"
            (dest / part).rename(moved)
            (dest / part).symlink_to(moved)
            self.assert_refused(self.leg(), str(moved))
        # A link beside the root is denied by its own name only: its target stays readable.
        sibling = self.tmpdir / "herd-bench" / "linked-sibling"
        sibling.parent.mkdir(exist_ok=True)
        sibling.symlink_to(outside)
        self.assert_refused(self.leg(env={**self.env, "HERD_BENCH_CACHE": str(outside)}), str(outside))
        # A snapshot that borrows objects from another repository.
        shutil.rmtree(self.cache)
        dest = self.cache / self.TASK / "demo"
        self.git(self.tmp, "clone", "-q", "--shared", str(self.upstream), str(dest))
        self.assert_refused(self.leg(), "alternates")

    def test_hidden_tests_in_a_readable_folder_are_refused(self):
        readable = self.tmp / "readable-examples"
        shutil.copytree(self.examples, readable)
        with mock.patch.object(rl, "EXAMPLES", readable):
            self.assert_refused(self.leg(), str(readable / self.TASK / "verifier"))
        planted = self.tmpdir / "stray" / "test_fixture_hidden.py"
        planted.parent.mkdir()
        planted.write_text("x")
        self.assert_refused(self.leg(), str(planted))

    def test_cache_in_a_denied_sibling_of_the_root_is_accepted(self):
        sibling = self.tmpdir / "herd-bench" / "my-cache"
        self.snapshot("demo", cache=sibling)
        code, out = self.leg(env={**self.env, "HERD_BENCH_CACHE": str(sibling)})
        self.assertEqual(code, 0, out)
        settings = json.loads((self.work().parent / "settings.json").read_text())
        self.assertIn(str(sibling), settings["sandbox"]["filesystem"]["denyRead"])


class TestRepoAttacks(RepoBase):
    def test_bad_input_arguments(self):
        base = ["--name", "leg", "--runs", "1", "--model", "m", "--dry-run"]
        self.assert_refused(run_main([*base, "--instance", "demo", "--prompt", str(self.prompt)], self.env, []), "--task")
        self.assert_refused(run_main([*base, "--instance", "demo", "--task", "nope"], self.env, []), "unknown task")
        self.assert_refused(self.leg(None), "--instance", "demo")
        self.assert_refused(self.leg("nope"), "nope", "demo")
        self.assert_refused(self.leg(""), "--instance")
        (self.task_dir / "instances.json").unlink()
        self.assert_refused(self.leg(), "instances.json")

    def test_bad_input_instances_file(self):
        for text in ("", "{", "{}", "[]", "3", '["demo"]', "[{}]", '[{"id": 3}]', "null"):
            self.instances(text)
            self.assert_refused(self.leg(), "instances.json")
        (self.task_dir / "instances.json").write_bytes(b"\xff\xfe[")
        self.assert_refused(self.leg(), "instances.json")
        (self.task_dir / "instances.json").unlink()
        (self.task_dir / "instances.json").mkdir()
        self.assert_refused(self.leg(), "instances.json")

    def test_bad_input_fields(self):
        for field in ("repo", "base_commit", "prompt"):
            for value in (None, "", 3, ["x"]):
                self.instances([self.entry("demo", **{field: value})])
                self.assert_refused(self.leg(), field)
        for instance in ("..", "a/b", "."):
            self.instances([self.entry(instance)])
            self.assert_refused(self.leg(instance), "id")
        for base in ("HEAD", "main", "0" * 40, self.base[:3], "--all"):
            self.instances([self.entry("demo", base_commit=base)])
            self.assert_refused(self.leg(), "commit")

    def test_bad_input_prompt_file(self):
        (self.task_dir / "empty.md").write_bytes(b"")
        (self.task_dir / "binary.md").write_bytes(b"\xff\xfe")
        (self.task_dir / "nul.md").write_bytes(b"a\0b")
        (self.examples / "outside.md").write_text("x")
        for name in ("absent.md", "empty.md", "binary.md", "nul.md", "verifier", "../outside.md",
                     "verifier/test_fixture_hidden.py"):
            self.instances([self.entry("demo", prompt=name)])
            self.assert_refused(self.leg(), "prompt")

    def test_bad_input_cache(self):
        shutil.rmtree(self.cache / self.TASK / "demo")
        self.assert_refused(self.leg(), str(self.cache / self.TASK / "demo"))
        dest = self.cache / self.TASK / "demo"
        dest.mkdir()
        self.assert_refused(self.leg(), "git repository")
        dest.rmdir()
        dest.write_text("x")
        self.assert_refused(self.leg(), "git repository")
        dest.unlink()
        shutil.rmtree(self.cache)
        self.assert_refused(self.leg(), str(self.cache))

    def test_bad_input_snapshot_with_a_missing_object(self):
        dest = self.snapshot("loose")
        for pack in (dest / ".git" / "objects" / "pack").glob("*.pack"):
            moved = self.tmp / pack.name
            pack.rename(moved)
            pack.with_suffix(".idx").unlink()
            with moved.open("rb") as data:
                subprocess.run(["git", "-C", str(dest), "unpack-objects", "-q"], stdin=data, check=True)
        blob = self.git(self.upstream, "rev-parse", f"{self.base}:README")
        obj = dest / ".git" / "objects" / blob[:2] / blob[2:]
        self.assertTrue(obj.is_file())
        obj.unlink()
        self.instances([self.entry("loose")])
        self.assert_refused(self.leg("loose"), "loose")

    def test_collision_same_id_twice_is_refused_and_shared_values_are_served(self):
        self.instances([self.entry("demo"), self.entry("demo", base_commit=self.future)])
        self.assert_refused(self.leg(), "twice")
        self.instances([self.entry("demo"), self.entry("demo")])
        self.assert_refused(self.leg(), "twice")
        self.snapshot("demo2")
        self.instances([self.entry("demo"), self.entry("demo2")])
        for instance in ("demo", "demo2"):
            code, out = self.leg(instance, name=instance)
            self.assertEqual(code, 0, out)
            self.assert_baseline(self.work(name=instance), self.base)

    def test_collision_paths_that_differ_only_in_case(self):
        blob = self.git(self.upstream, "hash-object", "-w", "--stdin", input="one\n")
        other = self.git(self.upstream, "hash-object", "-w", "--stdin", input="two\n")
        tree = self.git(self.upstream, "mktree", input=f"100644 blob {blob}\tName\n100644 blob {other}\tname\n")
        commit = self.git(self.upstream, "commit-tree", tree, "-m", "case")
        self.git(self.upstream, "branch", "case", commit)
        self.snapshot("case")
        self.instances([self.entry("case", base_commit=commit)])
        (self.tmp / "Probe").write_text("x")
        if (self.tmp / "probe").exists():
            self.assert_refused(self.leg("case"), "case")
        else:
            code, out = self.leg("case")
            self.assertEqual(code, 0, out)
            self.assert_baseline(self.work(), commit)

    def test_one_bad_part_other_entry_is_ignored_and_the_requested_one_fails(self):
        self.instances([self.entry("broken", base_commit=None, prompt="absent.md"), self.entry("demo")])
        code, out = self.leg()
        self.assertEqual(code, 0, out)
        shutil.rmtree(self.tmpdir / "herd-bench")
        self.assert_refused(self.leg("broken"), "base_commit")
        self.instances([{"repo": "x"}, self.entry("demo")])
        self.assert_refused(self.leg(), "id")

    def test_one_bad_part_submodule_content_would_be_missing(self):
        blob = self.git(self.upstream, "hash-object", "-w", "--stdin", input="one\n")
        tree = self.git(self.upstream, "mktree", input=f"100644 blob {blob}\tf\n160000 commit {self.base}\tvendored\n")
        commit = self.git(self.upstream, "commit-tree", tree, "-p", self.future, "-m", "sub")
        self.git(self.upstream, "branch", "sub", commit)
        self.snapshot("sub")
        self.instances([self.entry("sub", base_commit=commit)])
        self.assert_refused(self.leg("sub"), "submodule", "vendored")

    def test_recount_generated_repositories(self):
        import random
        rng = random.Random(260)
        names = ["a", "b c", "d.py", "\u00e9.txt", ".hidden", "x.log", "-dash"]
        for n in range(6):
            files = {"/".join(rng.sample(["p", "q", "r"], rng.randint(0, 3)) + [rng.choice(names)]):
                     rng.choice(["", "v\n", "w\r\n", "z" * 5000]) + str(n) for _ in range(rng.randint(1, 8))}
            sha = self.commit(files, f"gen {n}")
            self.commit({f"later{n}": "later"}, f"later {n}")
            self.snapshot(f"g{n}")
            self.instances([self.entry(f"g{n}", base_commit=sha)])
            code, out = self.leg(f"g{n}", name=f"g{n}")
            self.assertEqual(code, 0, out)
            work = self.work(name=f"g{n}")
            self.assert_baseline(work, sha)
            want = set(self.git(self.upstream, "ls-tree", "-r", "-z", "--name-only", sha).split("\0")) - {""}
            got = {p.relative_to(work).as_posix() for p in work.rglob("*")
                   if p.is_file() and p.relative_to(work).parts[0] != ".git"}
            self.assertEqual(got, want)
            self.assertEqual(out.count("run-1: cd "), 1)
            self.assertEqual(out.count("run-2: cd "), 1)

    def test_refusal_matches_a_plain_check_on_generated_entries(self):
        import random
        rng = random.Random(61)
        for n in range(12):
            instance = f"r{n}"
            cached = rng.random() < 0.7
            base = rng.choice([self.base, self.future, "f" * 40])
            prompt = rng.choice(["prompt-demo.md", "absent.md"])
            if cached:
                self.snapshot(instance)
            self.instances([self.entry(instance, base_commit=base, prompt=prompt)])
            servable = cached and base != "f" * 40 and (self.task_dir / prompt).is_file()
            code, out = self.leg(instance, name=instance)
            self.assertEqual(code, 0 if servable else 2, (cached, base, prompt, out))
            self.assertEqual((self.tmpdir / "herd-bench" / instance).exists(), servable)

    def test_other_reading_short_or_upper_sha_bare_clone_and_prompt_in_a_subfolder(self):
        self.snapshot("bare", "--bare")
        self.snapshot("shallow-tag", "--depth", "2", "--no-single-branch")
        (self.task_dir / "prompts").mkdir()
        (self.task_dir / "prompts" / "p.md").write_bytes(self.PROMPT)
        for instance in ("bare", "shallow-tag"):
            for base in (self.base, self.base[:10], self.base.upper()):
                self.instances([self.entry(instance, base_commit=base, prompt="prompts/p.md", repo="git@example.com:o/r")])
                code, out = self.leg(instance)
                self.assertEqual(code, 0, (instance, base, out))
                self.assert_baseline(self.work(), self.base)
                shutil.rmtree(self.tmpdir / "herd-bench")


class TestPython(Base):
    def test_old_python_is_refused_with_a_tag(self):
        env = {**self.env, "PATH": f"{self.fake_python(self.tmp / 'old', 'False')}{os.pathsep}{self.env['PATH']}"}
        code, out = run_main(self.args("--dry-run", "--herd-tag", "HEAD"), env, [str(self.tmpdir)])
        self.assertEqual(code, 2, out)
        self.assertIn("older than 3.11", out)
        self.assertFalse((self.tmpdir / "herd-bench" / "leg").exists())

    def test_python_under_home_is_refused_with_a_tag(self):
        env = {**self.env, "PATH": f"{self.fake_python(self.home / 'uv', 'True')}{os.pathsep}{self.env['PATH']}"}
        code, out = run_main(self.args("--dry-run", "--herd-tag", "HEAD"), env, [str(self.tmpdir)])
        self.assertEqual(code, 2, out)
        self.assertIn("inside HOME", out)

    def test_no_tag_needs_no_python_check(self):
        env = {**self.env, "PATH": f"{self.fake_python(self.tmp / 'old', 'False')}{os.pathsep}{self.env['PATH']}"}
        code, out = run_main(self.args("--dry-run"), env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)

    def test_python_option_copies_it_and_puts_it_first_on_path(self):
        src = self.home / "uv" / "cpython-3.12"
        self.fake_python(src, "True")
        env = {**self.env, "PATH": f"{self.fake_python(self.tmp / 'old', 'False')}{os.pathsep}{self.env['PATH']}"}
        code, out = run_main(self.args("--dry-run", "--herd-tag", "HEAD", "--python", str(src)), env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)
        run1 = self.tmpdir / "herd-bench" / "leg" / "run-1"
        self.assertTrue((run1 / "py" / "bin" / "python3").is_file())
        renv = rl.run_env(run1, env)
        self.assertTrue(renv["PATH"].startswith(str(run1 / "py" / "bin") + os.pathsep))
        self.assertEqual(shutil.which("python3", path=renv["PATH"]), str(run1 / "py" / "bin" / "python3"))

    def test_python_option_without_bin_python3_is_refused(self):
        (self.tmp / "empty").mkdir()
        code, out = run_main(self.args("--dry-run", "--python", str(self.tmp / "empty")), self.env, [str(self.tmpdir)])
        self.assertEqual(code, 2, out)
        self.assertIn("no bin/python3", out)

    def test_runs_keep_background_agents(self):
        renv = rl.run_env(self.tmp / "run-1", self.env)
        self.assertEqual(renv["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"], "0")
        self.assertEqual(renv["PATH"], self.env["PATH"])
        with mock.patch.object(rl.subprocess, "Popen") as popen:
            rl.start(["true"], self.tmp, self.tmp / "l", self.tmp / "e", self.env)
        self.assertEqual(popen.call_args.kwargs["env"]["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"], "0")


SANDBOX = shutil.which("sandbox-exec") if sys.platform == "darwin" else None


def run_sandboxed(cmd, deny, env, cwd):
    """Runs cmd with the folder `deny` unreadable: under sandbox-exec on macOS, the stand-in for the run sandbox."""
    if SANDBOX:
        profile = f'(version 1)(allow default)(deny file-read* (subpath "{os.path.realpath(deny)}"))'
        cmd = [SANDBOX, "-p", profile, *cmd]
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)


def site_of(venv_dir):
    return Path(sorted(glob.glob(str(Path(venv_dir) / "lib" / "python*" / "site-packages")))[0])


def shape(folder):
    """Relative paths of the files, links and folders under folder, without __pycache__ folders."""
    out = set()
    for cur, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        out |= {Path(cur, name).relative_to(folder).as_posix() for name in dirs + files}
    return out


def write_cfg(venv_dir, home, version="3.13"):
    (Path(venv_dir) / "pyvenv.cfg").write_text(f"home = {home}\ninclude-system-site-packages = false\n"
                                               f"version_info = {version}\n")


def set_version(venv_dir, value):
    cfg = Path(venv_dir) / "pyvenv.cfg"
    kept = [x for x in cfg.read_text().splitlines() if not x.startswith("version_info")]
    cfg.write_text("\n".join(kept + [f"version_info = {value}"]) + "\n")


class VenvBase(RepoBase):
    """RepoBase plus a stdlib venv with a stub pytest, built once per class and copied into the fixture cache."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tpl = Path(tempfile.mkdtemp(prefix="venv-template-"))
        cls.addClassCleanup(shutil.rmtree, cls.tpl, True)
        cls.template = cls.tpl / "venv"
        venv.create(cls.template, symlinks=True, with_pip=False)
        pytest_dir = site_of(cls.template) / "pytest"
        pytest_dir.mkdir()
        (pytest_dir / "__init__.py").write_text("")
        (pytest_dir / "__main__.py").write_text("print('stub-pytest 1.0')\n")

    def setUp(self):
        super().setUp()
        self.vroot = self.cache / self.TASK / "_venv"

    def copy_template(self, where):
        shutil.copytree(self.template, where, symlinks=True)
        return where

    def own(self, instance="demo"):
        return self.copy_template(self.vroot / instance)

    def shared(self):
        return self.copy_template(self.vroot)

    def run_dir(self, i=1, name="leg"):
        return self.tmpdir / "herd-bench" / name / f"run-{i}"

    def home_venv(self, where):
        """A venv whose interpreter sits under HOME, as a uv build does: its base is a link to a real folder that
        holds a copy of this interpreter and a link to the standard library. Returns (base link, real folder)."""
        maj, mino = sys.version_info[:2]
        real = self.home / "uv" / f"cpython-{maj}.{mino}.0-test"
        (real / "bin").mkdir(parents=True)
        shutil.copy2(os.path.realpath(sys.executable), real / "bin" / f"python{maj}.{mino}")
        (real / "lib").mkdir()
        (real / "lib" / f"python{maj}.{mino}").symlink_to(Path(os.__file__).resolve().parent)
        base = self.home / "uv" / f"cpython-{maj}.{mino}-test"
        base.symlink_to(real)
        (where / "bin").mkdir(parents=True)
        (where / "bin" / "python").symlink_to(base / "bin" / f"python{maj}.{mino}")
        (where / "bin" / "python3").symlink_to("python")
        site = where / "lib" / f"python{maj}.{mino}" / "site-packages"
        site.mkdir(parents=True)
        shutil.copytree(site_of(self.template) / "pytest", site / "pytest")
        write_cfg(where, base / "bin", f"{maj}.{mino}")
        return base, real

    def refuse(self, needle, instance="demo", *extra):
        code, out = self.leg(instance, *extra)
        self.assert_refused((code, out), needle)
        self.assertEqual(len(out.strip().splitlines()), 1, out)


class TestRepoVenv(VenvBase):
    def test_path_starts_with_a_copy_of_the_venv_in_both_layouts(self):
        for layout, make in (("own", self.own), ("shared", self.shared)):
            with self.subTest(layout):
                make()
                code, out = self.leg(name=layout)
                self.assertEqual(code, 0, out)
                for i in (1, 2):
                    run = self.run_dir(i, layout)
                    renv = rl.run_env(run, self.env)
                    self.assertEqual(renv["PATH"].split(os.pathsep)[0], str(run / "venv" / "bin"))
                    self.assertFalse((run / "venv").is_symlink())
                shutil.rmtree(self.vroot)

    def test_pytest_runs_in_the_sandbox_from_each_runs_own_copy(self):
        self.own()
        code, out = self.leg()
        self.assertEqual(code, 0, out)
        for i in (1, 2):
            run = self.run_dir(i)
            self.assertNotEqual(os.path.realpath(run / "venv"), str(self.vroot / "demo"))
            done = run_sandboxed([str(run / "venv" / "bin" / "python"), "-m", "pytest", "--version"], self.home,
                                 rl.run_env(run, self.env), run / "work")
            self.assertEqual((done.returncode, done.stdout.strip()), (0, "stub-pytest 1.0"), done.stderr)

    def test_home_interpreter_is_copied_and_no_link_or_file_points_back(self):
        base, real = self.home_venv(self.vroot / "demo")
        code, out = self.leg()
        self.assertEqual(code, 0, out)
        run = self.run_dir()
        copy_base = run / "venv-base"
        maj, mino = sys.version_info[:2]
        self.assertTrue((copy_base / "bin" / f"python{maj}.{mino}").is_file())
        self.assertIn(f"home = {copy_base / 'bin'}\n", (run / "venv" / "pyvenv.cfg").read_text())
        old = [str(self.cache), str(self.home / "uv"), str(real), str(base)]
        for top in (run / "venv", copy_base):
            for cur, dirs, files in os.walk(top):
                for name in dirs + files:
                    path = Path(cur, name)
                    if path.is_symlink():
                        text = os.readlink(path)
                    elif path.is_file() and path.stat().st_size < 100_000:
                        text = path.read_bytes().decode("utf-8", "replace")
                    else:
                        continue
                    for o in old:
                        self.assertNotIn(o, text, str(path))
        done = run_sandboxed([str(run / "venv" / "bin" / "python"), "-m", "pytest", "--version"], self.home,
                             rl.run_env(run, self.env), run / "work")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "stub-pytest 1.0"), done.stderr)

    def test_snapshot_paths_are_rewritten_and_another_instance_id_is_not(self):
        site = site_of(self.own())
        (site / "snap.pth").write_text(f"{self.cache / self.TASK / 'demo'}/src\n")
        (site / "other.pth").write_text(f"{self.cache / self.TASK / 'demo-2'}/src\n")
        code, out = self.leg()
        self.assertEqual(code, 0, out)
        copy = site_of(self.run_dir() / "venv")
        self.assertEqual((copy / "snap.pth").read_text(), f"{self.run_dir() / 'work'}/src\n")
        self.assertEqual((copy / "other.pth").read_text(), f"{self.cache / self.TASK / 'demo-2'}/src\n")

    def test_a_planted_hidden_name_in_the_venv_or_its_base_is_refused(self):
        (site_of(self.own()) / "test_fixture_hidden.py").write_text("x\n")
        self.refuse("test_fixture_hidden.py")
        shutil.rmtree(self.vroot)
        _, real = self.home_venv(self.vroot / "demo")
        (real / "bin" / "test_fixture_hidden.py").write_text("x\n")
        self.refuse("test_fixture_hidden.py")

    def test_data_beside_the_venv_is_never_copied(self):
        self.own()
        data = self.cache / self.TASK / "_data" / "demo"
        data.mkdir(parents=True)
        (data / "swe_row.json").write_text('{"secret": 1}\n')
        code, out = self.leg()
        self.assertEqual(code, 0, out)
        run = self.run_dir()
        self.assertEqual([p for p in run.rglob("*") if p.name == "swe_row.json"], [])
        self.assertNotIn('"secret"', "".join(p.read_text(errors="replace") for p in run.rglob("*") if p.is_file()))

    def test_a_readable_planted_file_still_refuses_with_a_venv(self):
        self.own()
        planted = self.tmpdir / "old" / "test_fixture_hidden.py"
        planted.parent.mkdir()
        planted.write_text("x\n")
        self.assert_refused(self.leg(), str(planted))  # preflight's list is several lines, as before

    def test_no_venv_and_no_requirements_behaves_as_before(self):
        code, out = self.leg()
        self.assertEqual(code, 0, out)
        for i in (1, 2):
            run = self.run_dir(i)
            self.assertFalse((run / "venv").exists())
            self.assertEqual(rl.run_env(run, self.env)["PATH"], self.env["PATH"])
        self.assert_baseline(self.work(), self.base)

    def test_version_file_is_written_and_git_stays_clean(self):
        self.instances([self.entry("demo", source="src", package="src", version="1.2.3")])
        self.own()
        code, out = self.leg()
        self.assertEqual(code, 0, out)
        work = self.work()
        self.assertIn('version = "1.2.3"', (work / "src" / "_version.py").read_text())
        self.assertIn("/src/_version.py", (work / ".git" / "info" / "exclude").read_text())
        self.assert_baseline(work, self.base)
        pth = (site_of(self.run_dir() / "venv") / "zz_run_work.pth").read_text()
        self.assertIn(str(work / "src"), pth)
        for given in ("", "/start", os.pathsep.join(["/start", "/start/src"])):  # after PYTHONPATH, before the rest:
            n = len([p for p in given.split(os.pathsep) if p])  # herd done runs the start commit's code first
            path = [*given.split(os.pathsep)[:n], "/site-packages"]
            with mock.patch.dict(os.environ, {"PYTHONPATH": given}), mock.patch.object(sys, "path", path):
                exec(pth, {})
                self.assertEqual(path.index(str(work / "src")), n)


class TestRepoVenvHerdPython(VenvBase):
    def setUp(self):
        super().setUp()
        self.old = self.own()
        set_version(self.old, "3.9")

    def test_old_venv_gets_a_python3_shim_that_sends_plugin_scripts_to_herd_python(self):
        code, out = self.leg("demo", "--herd-tag", "HEAD")
        self.assertEqual(code, 0, out)
        run = self.run_dir()
        shim = run / "venv" / "bin" / "python3"
        self.assertFalse(shim.is_symlink())
        self.assertIn(str(run / "plugin") + "/", shim.read_text())
        renv = rl.run_env(run, self.env)
        plugin = subprocess.run(["python3", str(run / "plugin" / "scripts" / "herd.py")], env=renv,
                                capture_output=True, text=True)
        self.assertEqual(plugin.stdout, "True\n", plugin.stderr)  # the herd python is the fake python3 on PATH
        plain = subprocess.run(["python3", "-c", "import sys; print(sys.prefix)"], env=renv,
                               capture_output=True, text=True)
        self.assertEqual(os.path.realpath(plain.stdout.strip()), os.path.realpath(run / "venv"), plain.stderr)

    def test_no_shim_for_python_3_12_or_without_the_tag(self):
        set_version(self.old, "3.12")
        code, out = self.leg("demo", "--herd-tag", "HEAD", name="v312")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.run_dir(name="v312") / "venv" / "bin" / "python3").is_symlink())
        set_version(self.old, "3.9")
        code, out = self.leg("demo", name="notag")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.run_dir(name="notag") / "venv" / "bin" / "python3").is_symlink())

    def test_the_base_interpreter_is_not_overwritten(self):
        code, out = self.leg("demo", "--herd-tag", "HEAD")
        self.assertEqual(code, 0, out)
        run = self.run_dir()
        target = os.path.realpath(self.template / "bin" / "python")
        self.assertEqual(os.path.realpath(run / "venv" / "bin" / "python"), target)
        with open(target, "rb") as f:
            self.assertNotEqual(f.read(2), b"#!")
        self.assertFalse((run / "venv" / "bin" / "python3").is_symlink())


class TestRepoVenvBadInput(VenvBase):
    def test_each_broken_venv_is_refused_with_one_line(self):
        def no_cfg(v):
            (v / "pyvenv.cfg").unlink()

        def unreadable(v):
            (v / "pyvenv.cfg").chmod(0)

        def not_utf8(v):
            (v / "pyvenv.cfg").write_bytes(b"home = \xff\xfe\n")

        def no_home(v):
            (v / "pyvenv.cfg").write_text("version_info = 3.13\n")

        def bad_version(v):
            set_version(v, "three")

        def dangling(v):
            (v / "bin" / "python").unlink()
            (v / "bin" / "python").symlink_to(v / "gone" / "python")

        def no_site(v):
            shutil.rmtree(site_of(v))

        cases = {"no cfg": (no_cfg, "pyvenv.cfg"), "unreadable cfg": (unreadable, "pyvenv.cfg"),
                 "not UTF-8 cfg": (not_utf8, "pyvenv.cfg"), "no home line": (no_home, "home"),
                 "bad version": (bad_version, "version"), "dangling python": (dangling, "bin/python"),
                 "no site-packages": (no_site, "site-packages")}
        for name, (damage, needle) in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.vroot, ignore_errors=True)
                damage(self.own())
                self.refuse(needle)

    def test_missing_or_odd_venv_shapes_are_refused(self):
        self.instances([self.entry("demo", requirements=["x==1"])])
        self.refuse("prefetch")
        self.instances([self.entry("demo")])
        self.vroot.mkdir(parents=True)
        (self.vroot / "demo").write_text("not a venv\n")
        self.refuse("demo")
        shutil.rmtree(self.vroot)
        write_cfg(self.own(), self.home / "bin")
        self.refuse("HOME")
        shutil.rmtree(self.vroot)
        fake = self.home / "fake"
        (fake / "bin").mkdir(parents=True)
        (fake / "bin" / "python3").write_text("#!/bin/sh\n")
        venv_dir = self.own()
        (venv_dir / "bin" / "python").unlink()
        (venv_dir / "bin" / "python").symlink_to(fake / "bin" / "python3")
        write_cfg(venv_dir, fake / "bin")
        self.refuse("os.py")

    def test_root_with_a_space_and_bad_entry_fields_are_refused(self):
        self.own()
        root = self.tmpdir / "has space" / "leg"
        self.refuse("space", "demo", "--root", str(root))
        self.assertFalse(root.exists())
        for field in ("source", "package", "version"):
            with self.subTest(field):
                self.instances([self.entry("demo", **{field: 3})])
                self.refuse(field)


class TestRepoVenvCollision(VenvBase):
    def test_own_and_shared_venv_together_are_refused(self):
        self.shared()
        self.own()
        self.refuse("two venvs")

    def test_two_instances_each_get_their_own_venv(self):
        self.snapshot("demo2")
        self.instances([self.entry("demo"), self.entry("demo2")])
        for instance in ("demo", "demo2"):
            (site_of(self.own(instance)) / "which.txt").write_text(instance)
        for instance in ("demo", "demo2"):
            code, out = self.leg(instance, name=instance)
            self.assertEqual(code, 0, out)
            copy = site_of(self.run_dir(name=instance) / "venv")
            self.assertEqual((copy / "which.txt").read_text(), instance)

    def test_duplicate_id_is_refused(self):
        self.own()
        self.instances([self.entry("demo"), self.entry("demo")])
        self.refuse("twice")


class TestRepoVenvOneBadPart(VenvBase):
    def setUp(self):
        super().setUp()
        self.snapshot("broken")
        self.instances([self.entry("demo"), self.entry("broken")])
        self.own("demo")
        (self.own("broken") / "pyvenv.cfg").unlink()

    def test_another_instances_broken_venv_is_ignored(self):
        code, out = self.leg("demo")
        self.assertEqual(code, 0, out)

    def test_the_requested_broken_venv_refuses(self):
        self.refuse("pyvenv.cfg", "broken")

    def test_a_copy_error_on_one_run_removes_the_whole_root(self):
        real = shutil.copytree

        def failing(src, dst, *args, **kwargs):
            if str(dst).endswith(os.path.join("run-2", "venv")):
                raise OSError(28, "No space left on device")
            return real(src, dst, *args, **kwargs)

        with mock.patch.object(rl.shutil, "copytree", side_effect=failing):
            self.refuse("No space left", "demo")


class TestRepoVenvRecount(VenvBase):
    def test_copies_hold_the_same_files_as_the_source(self):
        rng = random.Random(269)
        for n in range(3):
            with self.subTest(n):
                shutil.rmtree(self.vroot, ignore_errors=True)
                venv_dir = self.own()
                site = site_of(venv_dir)
                for k in range(rng.randint(0, 6)):
                    folder = site / rng.choice(["a", "b/c", "pkg", "__pycache__"])
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / f"f{k}.py").write_text("x" * rng.randint(0, 300))
                if rng.random() < 0.5:
                    os.symlink("../pytest", site / "alias")
                name = f"rc{n}"
                code, out = self.leg(name=name)
                self.assertEqual(code, 0, out)
                extra = (site.relative_to(venv_dir) / "zz_run_work.pth").as_posix()
                want = shape(venv_dir) | {extra}
                for i in (1, 2):
                    self.assertEqual(shape(self.run_dir(i, name) / "venv"), want)


class TestRepoVenvRefusal(VenvBase):
    def test_exactly_the_complete_venvs_are_accepted(self):
        rng = random.Random(61)
        env = {"HERD_BENCH_CACHE": str(self.cache), "HOME": str(self.home)}
        for _ in range(40):
            cfg = rng.choice(["ok", "no-home", "absent"])
            interp = rng.choice(["ok", "dangling", "absent"])
            site = rng.choice(["ok", "absent"])
            shutil.rmtree(self.vroot, ignore_errors=True)
            where = self.vroot / "demo"
            where.mkdir(parents=True)
            if cfg == "ok":
                write_cfg(where, f"{sys.prefix}/bin")
            elif cfg == "no-home":
                (where / "pyvenv.cfg").write_text("version_info = 3.13\n")
            if interp != "absent":
                (where / "bin").mkdir()
                target = sys.executable if interp == "ok" else where / "gone"
                (where / "bin" / "python").symlink_to(target)
            if site == "ok":
                (where / "lib" / "python3.13" / "site-packages").mkdir(parents=True)
            complete = (cfg, interp, site) == ("ok", "ok", "ok")
            state = (cfg, interp, site)
            if complete:
                self.assertEqual(rl.find_venv(self.TASK, {"id": "demo"}, env)["venv"], where.resolve(), state)
            else:
                with self.assertRaises(ValueError, msg=str(state)):
                    rl.find_venv(self.TASK, {"id": "demo"}, env)


class TestPackedPlugin(RepoBase):
    """A herd-history case is a past bug of Herd: the installed Herd holds the fix, so a run must not be shown it."""

    def plugin(self, task):
        run_dir = self.tmp / f"root-{task}" / "run-1"
        ns = rl.parse(["--task", task, "--herd-tag", "HEAD"])
        rl.create_run(run_dir.parent, 1, 1, ns, self.env)
        return run_dir / "plugin"

    def test_history_runs_get_scripts_that_run_and_show_no_code(self):
        packed, plain = self.plugin("herd-history"), self.plugin("swe-verified")
        for script in sorted((plain / "scripts").glob("*.py")):
            with self.subTest(script.name):
                shown = (packed / "scripts" / script.name).read_text()
                self.assertNotIn("def ", shown)
                self.assertEqual(set(shown.splitlines()) & set(script.read_text().splitlines()), set())
        for args in (["--help"], ["rules", "--names"], ["triage", "fix a typo"]):
            with self.subTest(args):
                a, b = (subprocess.run([sys.executable, str(p / "scripts" / "herd.py"), *args], cwd=self.tmp,
                                       capture_output=True, text=True) for p in (packed, plain))
                self.assertEqual((a.returncode, a.stdout, a.stderr), (b.returncode, b.stdout, b.stderr))
                self.assertTrue(a.stdout.strip())
        self.assertEqual(*((p / "skills/run/SKILL.md").read_text() for p in (packed, plain)))


class TestHerdToml(RepoBase):
    TOML = b'# a leg setting\r\n[models]\r\ndesign = "haiku"\r\n'

    def setUp(self):
        super().setUp()
        self.toml = self.tmp / "leg.toml"
        self.toml.write_bytes(self.TOML)

    def first_commit_files(self, work):
        return self.git(work, "show", "--name-only", "--format=", "HEAD").split()

    def test_file_is_in_the_baseline_commit_for_repository_and_plain_tasks(self):
        code, out = self.leg("demo", "--herd-tag", "HEAD", "--herd-toml", str(self.toml))
        self.assertEqual(code, 0, out)
        for i in (1, 2):
            work = self.work(i)
            self.assertEqual((work / "herd.toml").read_bytes(), self.TOML)
            self.assertEqual(self.git(work, "rev-list", "--all", "--count"), "1")
            self.assertEqual(self.git(work, "status", "--porcelain"), "")
            self.assertIn("herd.toml", self.first_commit_files(work))
            self.assertEqual(self.git(work, "show", "HEAD:src/app.py"), "print('bug')")
        code, out = run_main(["--name", "plain", "--runs", "1", "--model", "m", "--prompt", str(self.prompt), "--dry-run",
                              "--herd-tag", "HEAD", "--herd-toml", str(self.toml)], self.env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)
        work = self.work(1, "plain")
        self.assertEqual((work / "herd.toml").read_bytes(), self.TOML)
        self.assertEqual(self.git(work, "rev-list", "--all", "--count"), "1")
        self.assertEqual(self.first_commit_files(work), ["herd.toml"])
        self.assertEqual(self.git(work, "status", "--porcelain"), "")

    def test_herd_models_names_the_model_and_keeps_the_other_tables(self):
        self.toml.write_text('[models]\ndesign = "sonnet"\nbuild = "haiku"\n\n[floor]\nhigh = ["auth/**"]\n')
        code, out = self.leg("demo", "--herd-tag", "HEAD", "--herd-toml", str(self.toml), "--herd-models", "qwen4")
        self.assertEqual(code, 0, out)
        work = self.work(1)
        cfg = rl.tomllib.loads((work / "herd.toml").read_text())
        self.assertEqual(cfg, {"models": {"design": "qwen4", "build": "qwen4"}, "floor": {"high": ["auth/**"]}})
        self.assertEqual(self.git(work, "rev-list", "--all", "--count"), "1")
        self.assertEqual(self.git(work, "log", "--format=%s"), "baseline")
        self.assertEqual(self.git(work, "status", "--porcelain"), "")
        code, out = run_main(["--name", "plain", "--runs", "1", "--model", "m", "--prompt", str(self.prompt), "--dry-run",
                              "--herd-tag", "HEAD", "--herd-models", "qwen4"], self.env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)
        work = self.work(1, "plain")
        self.assertEqual(rl.tomllib.loads((work / "herd.toml").read_text()), {"models": {"design": "qwen4", "build": "qwen4"}})
        self.assertEqual(self.git(work, "rev-list", "--all", "--count"), "1")
        self.assertEqual(self.git(work, "status", "--porcelain"), "")

    def test_herd_models_keeps_top_level_keys_out_of_models(self):
        text = ('path_extensions = ["py"]\n\n[models]\ndesign = "sonnet"  # tier\nbuild = "haiku"\n\n'
                '[[hooks]]\nname = "a"\n\n[floor]\nhigh = ["auth/**"]\n')
        cfg = rl.tomllib.loads(rl.with_models(text, "qwen4"))
        self.assertEqual(cfg, {"path_extensions": ["py"], "models": {"design": "qwen4", "build": "qwen4"},
                               "hooks": [{"name": "a"}], "floor": {"high": ["auth/**"]}})
        repo = rl.tomllib.loads(rl.with_models((Path(rl.__file__).parents[3] / "herd.toml").read_text(), "q"))
        self.assertEqual(repo["models"], {"design": "q", "build": "q"})
        self.assertIn("path_extensions", repo)
        self.assertEqual(rl.tomllib.loads(rl.with_models("", "q")), {"models": {"design": "q", "build": "q"}})

    def test_every_run_starts_without_mcp_servers(self):
        base = ["--name", "x", "--runs", "1", "--model", "m", "--prompt", "p"]
        for extra in ([], ["--herd-tag", "HEAD"], ["--herd-tag", "HEAD", "--herd-models", "q"]):
            self.assertIn("--strict-mcp-config", rl.build_command(rl.parse(base + extra), "p", self.tmp), extra)

    def test_herd_models_refusals(self):
        self.assert_refused(self.leg("demo", "--herd-models", "qwen4"), "--herd-tag")
        self.assert_refused(self.leg("demo", "--herd-tag", "HEAD", "--herd-models", " "), "one model name")
        self.assert_refused(self.leg("demo", "--herd-tag", "HEAD", "--herd-models", 'a"b'), "one model name")

    def test_default_has_no_toml(self):
        self.assertEqual(self.leg()[0], 0)
        self.assertFalse((self.work() / "herd.toml").exists())
        self.assert_baseline(self.work(), self.base)
        code, out = run_main(["--name", "plain", "--runs", "1", "--model", "m", "--prompt", str(self.prompt), "--dry-run"],
                             self.env, [str(self.tmpdir)])
        self.assertEqual(code, 0, out)
        self.assertEqual(os.listdir(self.work(1, "plain")), [".git"])

    def test_refusals(self):
        self.assert_refused(self.leg("demo", "--herd-toml", str(self.toml)), "--herd-tag")
        bad = self.tmp / "bad.toml"
        bad.write_text("[models\ndesign = \n")
        self.assert_refused(self.leg("demo", "--herd-tag", "HEAD", "--herd-toml", str(bad)), "TOML")
        binary = self.tmp / "bin.toml"
        binary.write_bytes(b"\xff\xfe\x00")
        self.assert_refused(self.leg("demo", "--herd-tag", "HEAD", "--herd-toml", str(binary)), "TOML")
        self.assert_refused(self.leg("demo", "--herd-tag", "HEAD", "--herd-toml", str(self.tmp / "none.toml")), "TOML")
        self.assertFalse((self.tmpdir / "herd-bench" / "leg").exists())


if __name__ == "__main__":
    unittest.main()
