"""Tests for the swe-verified benchmark: instances, prefetch, scoring and run_leg's use of the cache.

Offline classes build a fake cache from a local git repository, a mocked dataset row, a mocked uv and a mocked
pytest runner. The real-cache tests (TestInstances, TestPrefetch, TestScoring, TestRunLeg, TestRecount) need
`python3 prefetch.py` to have run: they skip without it, and fail when SWE_REQUIRE_CACHE=1. No test uses the network.

  cd examples/swe-verified && python3 -m unittest test_swe
"""
import contextlib
import functools
import glob
import hashlib
import io
import json
import os
import re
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
VERIFIER = HERE.parent / "supermarket-route" / "verifier"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(VERIFIER))
import prefetch  # noqa: E402
import run_leg as rl  # noqa: E402
import swe_verify  # noqa: E402

ENTRIES = prefetch.load_instances()
REAL_CACHE = prefetch.cache_root(os.environ).parent
REAL_ROOT = prefetch.cache_root(os.environ)
REQUIRE_CACHE = os.environ.get("SWE_REQUIRE_CACHE") == "1"
ID = "demo__demo-1"
REAL_ID = "pallets__flask-5014"
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
BASE_SRC = "def value():\n    return 1\n"
FIXED_SRC = "def value():\n    return 2\n"
BASE_TEST = "from pkg.mod import value\n\n\ndef test_ok():\n    assert value() > 0\n"
FIXED_TEST = BASE_TEST + "\n\ndef test_fixed():\n    assert value() == 2\n"
FAIL = ["tests/test_mod.py::test_fixed"]
PASS = ["tests/test_mod.py::test_ok"]
# The cases scored before the held-out split existed: they were used to tune Herd, so they stay in dev.
TUNED = {"pallets__flask-5014", "psf__requests-5414", "pytest-dev__pytest-5262", "pytest-dev__pytest-7432",
         "pytest-dev__pytest-7982", "pytest-dev__pytest-5631", "pytest-dev__pytest-7236", "pytest-dev__pytest-7324",
         "pytest-dev__pytest-7490", "pytest-dev__pytest-7571", "pytest-dev__pytest-8399"}
PATCH_HEADER = re.compile(r"^(diff --git |\+\+\+ b/|--- a/)", re.M)


def run_sandboxed(cmd, deny, env, cwd):
    """Runs cmd with the folder `deny` unreadable: under sandbox-exec on macOS, the stand-in for the run sandbox."""
    if sys.platform == "darwin" and shutil.which("sandbox-exec"):
        profile = f'(version 1)(allow default)(deny file-read* (subpath "{os.path.realpath(deny)}"))'
        cmd = ["sandbox-exec", "-p", profile, *cmd]
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)


def real_cache_ready():
    return all((REAL_ROOT / "_data" / iid / prefetch.READY).exists() for iid in ENTRIES)


def needs_cache(test):
    """Skips a real-cache test when the cache is not prefetched; fails instead when SWE_REQUIRE_CACHE=1."""
    @functools.wraps(test)
    def wrapper(self, *args, **kwargs):
        if not real_cache_ready():
            message = "the real cache is not prefetched (run python3 prefetch.py)"
            if REQUIRE_CACHE:
                self.fail(message)
            self.skipTest(message)
        return test(self, *args, **kwargs)
    return wrapper


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd,
                          env=GIT_ENV, check=True, capture_output=True, text=True).stdout.strip()


def tree_digest(folder):
    """Every file under folder (not .git) with its sha256, to show that a folder did not change."""
    out = {}
    for cur, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            path = os.path.join(cur, name)
            out[os.path.relpath(path, folder)] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return out


def as_list(value):
    return json.loads(value) if isinstance(value, str) else value


def assert_refused(test, code, out, err):
    test.assertEqual(code, 2, err)
    test.assertEqual(out, "")
    test.assertEqual(err.count("\n"), 1, err)
    test.assertNotIn("Traceback", err)


def run_verify(argv, env, runner=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = swe_verify.main(argv, env=env, runner=runner or swe_verify.run_tests)
    return code, out.getvalue(), err.getvalue()


def run_prefetch(argv, env, fetch=None, run=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = prefetch.main(argv, env=env, fetch=fetch, run=run, check_tools=False)
    return code, out.getvalue(), err.getvalue()


class Fixture(unittest.TestCase):
    """A local origin repository with one bug, a cache cloned from it, and a dataset row for it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="swe-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.origin = self.tmp / "origin"
        self.origin.mkdir()
        git(self.origin, "init", "-q")
        self.write(self.origin, {"src/pkg/mod.py": BASE_SRC, "tests/test_mod.py": BASE_TEST})
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "-q", "-m", "base")
        self.base = git(self.origin, "rev-parse", "HEAD")
        self.test_patch = self.diff_after({"tests/test_mod.py": FIXED_TEST})
        self.gold_patch = self.diff_after({"src/pkg/mod.py": FIXED_SRC})
        self.cache = Path(tempfile.mkdtemp(prefix="cache-", dir=self.tmp))
        self.env = {"HERD_BENCH_CACHE": str(self.cache)}
        self.instances = self.tmp / "instances.json"
        self._patched = False

    def write(self, folder, files):
        for name, text in files.items():
            path = Path(folder, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def diff_after(self, edits):
        scratch = Path(tempfile.mkdtemp(prefix="scratch-", dir=self.tmp))
        git(self.tmp, "clone", "-q", str(self.origin), str(scratch))
        self.write(scratch, edits)
        return subprocess.run(["git", "diff"], cwd=scratch, env=GIT_ENV, capture_output=True, text=True,
                              check=True).stdout

    def entry(self, **over):
        base = {"id": ID, "repo": str(self.origin), "base_commit": self.base, "prompt": f"prompts/{ID}.md",
                "python": "3.11", "source": "src", "package": "src/pkg", "requirements": ["pytest==7.4.4"]}
        base.update(over)
        return base

    def row(self, **over):
        base = {"instance_id": ID, "base_commit": self.base, "repo": str(self.origin),
                "problem_statement": "value is wrong\r\n", "FAIL_TO_PASS": json.dumps(FAIL),
                "PASS_TO_PASS": json.dumps(PASS), "test_patch": self.test_patch, "patch": self.gold_patch}
        base.update(over)
        return base

    def use_fake_instances(self, entries):
        """Points prefetch.INSTANCES at a fake file for the rest of the test."""
        self.instances.write_text(json.dumps(entries))
        if not self._patched:
            patcher = mock.patch.object(prefetch, "INSTANCES", self.instances)
            patcher.start()
            self.addCleanup(patcher.stop)
            self._patched = True

    def make_cache(self, row=None, ready=True, entry=None):
        """A fake cache for ID: row files, a snapshot cloned from the origin, a venv stub, and the ready marker."""
        self.use_fake_instances([entry or self.entry()])
        root = self.cache / "swe-verified"
        data = root / "_data" / ID
        data.mkdir(parents=True)
        (data / "swe_row.json").write_text(json.dumps(self.row() if row is None else row))
        (data / "swe_test.patch").write_bytes(self.test_patch.encode("utf-8"))
        (data / "swe_gold.patch").write_bytes(self.gold_patch.encode("utf-8"))
        if ready:
            (data / prefetch.READY).write_text("")
        git(self.tmp, "clone", "-q", str(self.origin), str(root / ID))
        (root / "_venv" / ID / "bin").mkdir(parents=True)
        (root / "_venv" / ID / "bin" / "python").symlink_to(sys.executable)
        return root

    def work(self, src=None, tests=None, commit=False):
        """A clone of the origin as a run's work folder, with optional edits and an optional commit."""
        work = Path(tempfile.mkdtemp(prefix="work-", dir=self.tmp))
        git(self.tmp, "clone", "-q", str(self.origin), str(work))
        if src is not None:
            (work / "src/pkg/mod.py").write_text(src)
        if tests is not None:
            (work / "tests/test_mod.py").write_text(tests)
        if commit:
            git(work, "add", "-A")
            git(work, "commit", "-q", "-m", "run")
        return work

    def scoring_runner(self, python, copy, source, files, tmp):
        """Stands for pytest: test_fixed passes only when the fix and the test patch are both in the copy."""
        src = Path(copy, "src/pkg/mod.py").read_text()
        tests = Path(copy, "tests/test_mod.py").read_text()
        fixed = "return 2" in src and "def test_fixed" in tests
        return {FAIL[0]: "passed" if fixed else "failed", PASS[0]: "passed"}

    def fake_run(self, calls):
        """Stands for uv: records each call, and gives a venv a python. Other commands (git) really run."""
        def run(args, cwd=None):
            if args[0] != "uv":
                return prefetch.run_cmd(args, cwd=cwd)
            calls.append(args)
            if args[1] == "venv":
                python = Path(args[-1]) / "bin" / "python"
                python.parent.mkdir(parents=True)
                python.symlink_to(sys.executable)
            return subprocess.CompletedProcess(args, 0, "", "")
        return run


class TestInstances(Fixture):
    def test_instances_file_lists_twenty_nine_instances(self):
        self.assertEqual(len(ENTRIES), 29)
        for iid, entry in ENTRIES.items():
            with self.subTest(iid):
                self.assertTrue(entry["repo"].startswith("https://github.com/") and entry["repo"].endswith(".git"))
                self.assertTrue((HERE / entry["prompt"]).is_file())
                self.assertIn(entry["python"], ("3.9", "3.11"))
                self.assertIn(entry["split"], ("dev", "heldout"))

    def test_held_out_cases_are_new_and_cover_each_new_repository(self):
        held = {iid for iid, e in ENTRIES.items() if e["split"] == "heldout"}
        self.assertGreaterEqual(len(held), 9)
        self.assertFalse(held & TUNED, "a case used before this split was made cannot be held out")
        self.assertEqual({iid.split("__")[0] for iid in held}, {"pytest-dev", "sphinx-doc", "sympy"})

    def test_pytest_5840_stays_out(self):
        """Its hidden tests check the type of an internal cache key that the issue never names (examples/SUITE.md).
        Its prompt stays, as a request of the M5 routing suite (tests/routing_eval.json)."""
        self.assertNotIn("pytest-dev__pytest-5840", ENTRIES)

    def test_readme_lists_every_instance_in_the_selection_table(self):
        table = (HERE / "README.md").read_text().split("## Selection", 1)[1].split("\n## ", 1)[0]
        for iid, entry in ENTRIES.items():
            with self.subTest(iid):
                rows = [ln for ln in table.splitlines() if ln.startswith(f"| {iid} |")]
                self.assertEqual(len(rows), 1)
                self.assertIn(f"| {entry['split']} |", rows[0])

    def test_readme_names_every_instance_as_easy_or_hard(self):
        readme = (HERE / "README.md").read_text()
        easy = readme.split("Easy instances", 1)[1].split("Hard instances", 1)[0]
        hard = readme.split("Hard instances", 1)[1].split("\n\n", 1)[0]
        for iid in ENTRIES:
            with self.subTest(iid):
                self.assertEqual((iid in easy) + (iid in hard), 1)

    def test_prompts_are_listed_and_kept_as_bytes(self):
        self.assertIn("prompts/*.md -text", (HERE / ".gitattributes").read_text())

    def test_no_patch_text_in_the_folder(self):
        for path in HERE.rglob("*"):
            if path.is_file() and path.suffix in (".json", ".md", ".py"):
                self.assertIsNone(PATCH_HEADER.search(path.read_text(errors="replace")), path.name)

    @needs_cache
    def test_real_prompts_equal_the_dataset_problem_statement(self):
        for iid, entry in ENTRIES.items():
            with self.subTest(iid):
                row = json.loads((REAL_ROOT / "_data" / iid / "swe_row.json").read_bytes())
                self.assertEqual((HERE / entry["prompt"]).read_bytes(), row["problem_statement"].encode("utf-8"))

    @needs_cache
    def test_real_cached_patch_headers_are_not_in_the_folder(self):
        for iid in ENTRIES:
            for name in ("swe_test.patch", "swe_gold.patch"):
                text = (REAL_ROOT / "_data" / iid / name).read_text(errors="replace")
                for header in re.findall(r"^diff --git .*$", text, re.M):
                    for path in HERE.iterdir():
                        if path.name != "test_swe.py" and path.is_file():
                            self.assertNotIn(header, path.read_text(errors="replace"), path.name)


class TestPrefetch(Fixture):
    def test_fills_the_cache_then_skips_ready_instances(self):
        self.use_fake_instances([self.entry()])
        calls = []
        code, out, err = run_prefetch([ID], self.env, lambda iid: self.row(), self.fake_run(calls))
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"{ID}: ready", out)
        root = self.cache / "swe-verified"
        self.assertEqual(git(root / ID, "rev-parse", "HEAD"), self.base)
        self.assertEqual((root / "_data" / ID / "swe_gold.patch").read_text(), self.gold_patch)
        self.assertEqual([c[1] for c in calls], ["venv", "pip"])
        self.assertIn("pytest==7.4.4", calls[1])
        calls.clear()
        code, out, _ = run_prefetch([ID], self.env, lambda iid: self.fail("fetched"), self.fake_run(calls))
        self.assertEqual((code, f"{ID}: skipped" in out, calls), (0, True, []))

    def test_row_with_another_base_commit_leaves_no_marker(self):
        self.use_fake_instances([self.entry()])
        code, _, err = run_prefetch([ID], self.env, lambda iid: self.row(base_commit="0" * 40), self.fake_run([]))
        self.assertEqual(code, 1)
        self.assertIn(ID, err)
        self.assertFalse((self.cache / "swe-verified" / "_data" / ID / prefetch.READY).exists())

    @needs_cache
    def test_real_snapshots_and_venvs_match_instances(self):
        for iid, entry in ENTRIES.items():
            with self.subTest(iid):
                self.assertEqual(git(REAL_ROOT / iid, "rev-parse", "HEAD"), entry["base_commit"])
                self.assertTrue((REAL_ROOT / iid / entry["package"]).is_dir())
                python = str(REAL_ROOT / "_venv" / iid / "bin" / "python")
                version = subprocess.run([python, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                                         capture_output=True, text=True, check=True).stdout.strip()
                self.assertEqual(version, entry["python"])
                installed = self.installed(python)
                for pin in entry["requirements"]:
                    name, pinned = pin.split("==", 1)
                    self.assertEqual(installed.get(re.sub(r"[-_.]+", "-", name).lower()), pinned, pin)

    def installed(self, python):
        code = ("import importlib.metadata as m, json; print(json.dumps([[d.metadata['Name'] or '', d.version] "
                "for d in m.distributions()]))")
        found = subprocess.run([python, "-c", code], capture_output=True, text=True, check=True).stdout
        return {re.sub(r"[-_.]+", "-", name).lower(): version for name, version in json.loads(found)}


    def test_a_changed_entry_is_fetched_again(self):
        self.use_fake_instances([self.entry()])
        self.assertEqual(run_prefetch([ID], self.env, lambda iid: self.row(), self.fake_run([]))[0], 0)
        self.use_fake_instances([self.entry(requirements=["pytest==7.4.3"])])
        calls = []
        code, out, err = run_prefetch([ID], self.env, lambda iid: self.row(), self.fake_run(calls))
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"{ID}: ready", out)
        self.assertIn("pytest==7.4.3", calls[1])


class TestScoring(Fixture):
    def test_scoring_copy_leaves_import_caches_in_original_workspace(self):
        files = {"tests/conftest.py": "# test setup", "tests/__pycache__/conftest.pyc": "stale",
                 ".pytest_cache/v/cache/nodeids": "[]", "src/pkg/__pycache__/mod.pyc": "old",
                 "tests/.pytest_cache/sample": "old", "tests/untracked.py": "# candidate test"}
        self.write(self.origin, files)
        copy = self.tmp / "copy"
        swe_verify.copy_work(self.origin, copy)
        for name, contents in files.items():
            self.assertEqual((self.origin / name).read_text(), contents)
            if name.endswith(".py"):
                self.assertEqual((copy / name).read_text(), contents)
            else:
                self.assertFalse((copy / name).exists(), name)
        self.assertFalse((copy / ".git/index").exists())

    def test_version_file_replaces_a_link_and_leaves_its_target(self):
        outside = self.tmp / "outside.py"
        outside.write_text("keep\n")
        (self.tmp / "copy" / "pkg").mkdir(parents=True)
        (self.tmp / "copy" / "pkg" / "_version.py").symlink_to(outside)
        swe_verify.write_version(str(self.tmp / "copy"), {"package": "pkg", "version": "1.0"})
        self.assertEqual(outside.read_text(), "keep\n")
        text = (self.tmp / "copy" / "pkg" / "_version.py").read_text()
        self.assertIn('version = "1.0"', text)
        scope = {}
        exec(text, scope)
        self.assertEqual(scope["version_tuple"], (1, 0))

    @needs_cache
    def test_gold_patch_resolves_and_base_does_not(self):
        for iid in ENTRIES:
            with self.subTest(iid):
                snap = REAL_ROOT / iid
                before = (git(snap, "rev-parse", "HEAD"), git(snap, "status", "--porcelain"))
                work = Path(tempfile.mkdtemp(prefix="gold-", dir=self.tmp)) / "work"
                shutil.copytree(snap, work, symlinks=True, ignore=shutil.ignore_patterns(".git"))
                subprocess.run(["git", "apply", str(REAL_ROOT / "_data" / iid / "swe_gold.patch")], cwd=work,
                               check=True)
                state = tree_digest(work)
                code, out, _ = run_verify([str(work), iid], None)
                self.assertEqual(code, 0)
                self.assertIn(f"{iid} resolved=yes", out)
                self.assertEqual(tree_digest(work), state)
                code, out, _ = run_verify([str(snap), iid], None)
                self.assertEqual(code, 0)
                self.assertIn(f"{iid} resolved=no", out)
                self.assertEqual(before, (git(snap, "rev-parse", "HEAD"), git(snap, "status", "--porcelain")))


class TestRunLeg(Fixture):
    @needs_cache
    def test_dry_run_seeds_work_at_the_base_commit(self):
        outside = Path(tempfile.mkdtemp(prefix="swe-leg-"))
        self.addCleanup(shutil.rmtree, outside, True)
        root = outside / "root"
        env = dict(os.environ)
        home = Path(os.path.realpath(env.get("HOME", os.path.expanduser("~"))))
        self.assertNotIn(str(home), str(root))
        argv = ["--name", "swe-check", "--runs", "1", "--model", "m", "--task", "swe-verified", "--instance", REAL_ID,
                "--dry-run", "--root", str(root)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = rl.run(argv, env=env, scan_dirs=[])
        self.assertEqual(code, 0, out.getvalue())
        work = root / "run-1" / "work"
        prompt = (HERE / ENTRIES[REAL_ID]["prompt"]).read_bytes().decode("utf-8")
        self.assertIn(shlex.quote(prompt), out.getvalue())
        self.assertEqual(git(work, "rev-list", "--count", "HEAD"), "1")
        self.assertEqual(git(work, "remote"), "")
        base_tree = git(REAL_ROOT / REAL_ID, "rev-parse", f"{ENTRIES[REAL_ID]['base_commit']}^{{tree}}")
        self.assertEqual(git(work, "rev-parse", "HEAD^{tree}"), base_tree)


class TestRunVenv(Fixture):
    """The run's copy of the instance venv: first on PATH, package resolved from work/. The offline test uses a
    stdlib venv; the real-cache test runs the instances under sandbox-exec (it needs `python3 prefetch.py`)."""

    def examples_with(self, entry):
        examples = self.tmp / "examples"
        (examples / "swe-verified" / "prompts").mkdir(parents=True)
        (examples / "swe-verified" / "prompts" / f"{ID}.md").write_text("fix it\n")
        (examples / "swe-verified" / "instances.json").write_text(json.dumps([entry]))
        return examples

    def dry_run(self, examples, instance, root, env):
        out = io.StringIO()
        argv = ["--name", "venv-check", "--runs", "1", "--model", "m", "--task", "swe-verified", "--instance",
                instance, "--dry-run", "--root", str(root)]
        with mock.patch.object(rl, "EXAMPLES", examples), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            code = rl.run(argv, env=env, scan_dirs=[])
        return code, out.getvalue()

    def test_copy_resolves_the_package_from_work_not_the_snapshot(self):
        root_cache = self.make_cache()
        venv_dir = root_cache / "_venv" / ID
        shutil.rmtree(venv_dir)
        venv.create(venv_dir, symlinks=True, with_pip=False)
        site = Path(glob.glob(str(venv_dir / "lib" / "python*" / "site-packages"))[0])
        (site / "pkg").mkdir()  # a stale installed copy, with no __init__.py, so work/src can win
        (site / "pkg" / "mod.py").write_text("STALE = True\n")
        (site / "stale.pth").write_text(f"{root_cache / ID / 'src'}\n")
        pytest_dir = site / "pytest"
        pytest_dir.mkdir()
        (pytest_dir / "__init__.py").write_text("")
        (pytest_dir / "__main__.py").write_text("print('stub-pytest 1.0')\n")
        examples = self.examples_with(self.entry())
        env = {"HOME": str(self.tmp / "home"), "HERD_BENCH_CACHE": str(self.cache), "TMPDIR": str(self.tmp),
               "PATH": os.environ["PATH"]}
        root = self.tmp / "swe-root"
        code, out = self.dry_run(examples, ID, root, env)
        self.assertEqual(code, 0, out)
        run = Path(os.path.realpath(root)) / "run-1"
        renv = rl.run_env(run, env)
        self.assertEqual(renv["PATH"].split(os.pathsep)[0], str(run / "venv" / "bin"))
        probe = subprocess.run([str(run / "venv" / "bin" / "python"), "-I", "-c",
                                "import pkg.mod; print(pkg.mod.__file__)"], cwd=run / "work", env=renv,
                               capture_output=True, text=True)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertTrue(probe.stdout.strip().startswith(str(Path(os.path.realpath(run)) / "work" / "src")),
                        probe.stdout)
        for cur, dirs, files in os.walk(run / "venv"):
            for name in dirs + files:
                path = Path(cur, name)
                text = os.readlink(path) if path.is_symlink() else (
                    path.read_bytes().decode("utf-8", "replace") if path.is_file() else "")
                self.assertNotIn(str(root_cache / ID), text, str(path))

    @needs_cache
    def test_real_venvs_run_pytest_and_import_the_package_from_work(self):
        real_home = os.path.realpath(os.environ.get("HOME", os.path.expanduser("~")))
        for iid, entry in ENTRIES.items():
            with self.subTest(iid):
                root = Path(tempfile.mkdtemp(prefix="swe-venv-"))
                self.addCleanup(shutil.rmtree, root, True)
                out = io.StringIO()
                argv = ["--name", "venv", "--runs", "1", "--model", "m", "--task", "swe-verified", "--instance", iid,
                        "--dry-run", "--root", str(root / "root")]
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    code = rl.run(argv, env=dict(os.environ), scan_dirs=[])
                self.assertEqual(code, 0, out.getvalue())
                run = Path(os.path.realpath(root / "root")) / "run-1"
                work = run / "work"
                renv = {**rl.run_env(run, dict(os.environ)), "PYTHONDONTWRITEBYTECODE": "1"}
                python = str(run / "venv" / "bin" / "python")
                done = run_sandboxed([python, "-m", "pytest", "--version"], real_home, renv, work)
                self.assertEqual(done.returncode, 0, done.stderr)
                name = entry["package"].split("/")[-1]
                imported = run_sandboxed([python, "-I", "-c", f"import {name}; print({name}.__file__)"], real_home,
                                         renv, work)
                self.assertEqual(imported.returncode, 0, imported.stderr)
                self.assertTrue(imported.stdout.strip().startswith(str(work)), imported.stdout)
                test_file = real_test_file(work, iid)
                collected = run_sandboxed([python, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                                           str(test_file)], real_home, renv, work)
                self.assertEqual(collected.returncode, 0, collected.stdout[-2000:] + collected.stderr[-2000:])
                self.assertEqual(git(work, "status", "--porcelain"), "")


def real_test_file(work, iid):
    """A test file to collect: one the test patch names that is already in work (sympy keeps its tests beside the
    code), else the first test_*.py under tests/ or testing/, leaving out sphinx's test roots."""
    named = swe_verify.patch_paths((REAL_ROOT / "_data" / iid / "swe_test.patch").read_bytes())
    for rel in named:
        if Path(rel).name.startswith("test_") and rel.endswith(".py") and (work / rel).is_file():
            return work / rel
    return next(p for p in sorted(work.rglob("test_*.py"))
                if p.relative_to(work).parts[0] in ("tests", "testing") and "roots" not in p.relative_to(work).parts)


class TestReadme(unittest.TestCase):
    def setUp(self):
        self.text = (HERE / "README.md").read_text(encoding="utf-8")

    def test_licences_are_named(self):
        for needle in ("SWE-bench", "MIT", "BSD-3-Clause", "Apache 2.0", "pytest"):
            self.assertIn(needle, self.text)

    def test_contamination_caveat_is_stated(self):
        self.assertIn("contamination", self.text.lower())
        self.assertIn("deltas", self.text)
        self.assertIn("absolute scores", self.text)

    def test_commands_are_given(self):
        for needle in ("python3 prefetch.py", "python3 ../supermarket-route/verifier/run_leg.py --task swe-verified",
                       "--instance", "--runs 10", "--model claude-haiku-5-5", "python3 swe_verify.py",
                       "python3 -m unittest test_swe", "uv", "Python 3.11"):
            self.assertIn(needle, self.text)

    def test_tests_that_need_the_prefetch_are_named(self):
        for name in ("TestInstances", "TestPrefetch", "TestScoring", "TestRunLeg", "TestRunVenv"):
            self.assertIn(name, self.text)

    def test_plain_ascii_without_emoji_or_em_dashes(self):
        self.assertTrue(all(ord(ch) < 128 for ch in self.text), "non-ASCII character")
        self.assertNotIn("\u2014", self.text)


class TestBadInput(Fixture):
    def test_prefetch_refuses_unknown_and_option_arguments(self):
        self.use_fake_instances([self.entry()])
        for argv in ([ID + "x"], ["--all"]):
            with self.subTest(argv):
                assert_refused(self, *run_prefetch(argv, self.env))

    def test_missing_malformed_and_empty_instances_files(self):
        for text in (None, "{", "[]", "{}", "[1]", json.dumps([{"id": ID}])):
            with self.subTest(text):
                self.use_fake_instances([])
                if text is None:
                    self.instances.unlink()
                else:
                    self.instances.write_text(text)
                assert_refused(self, *run_prefetch([], self.env))

    def test_verify_refuses_bad_arguments_and_folders(self):
        self.make_cache()
        file_path = self.tmp / "file.txt"
        file_path.write_text("x")
        scenarios = {
            "no arguments": [],
            "one argument": [str(self.work())],
            "unknown id": [str(self.work()), ID + "x"],
            "empty id": [str(self.work()), ""],
            "missing folder": [str(self.tmp / "nope"), ID],
            "a file": [str(file_path), ID],
            "no package folder": [str(self.origin.parent), ID],
        }
        for name, argv in scenarios.items():
            with self.subTest(name):
                assert_refused(self, *run_verify(argv, self.env, self.scoring_runner))

    def test_command_line_refusal_is_one_line(self):
        env = {**os.environ, "HERD_BENCH_CACHE": str(self.tmp / "empty")}
        for script, argv in ((HERE / "swe_verify.py", []), (HERE / "prefetch.py", ["no-such-id"])):
            with self.subTest(script.name):
                done = subprocess.run([sys.executable, str(script), *argv], capture_output=True, text=True, env=env)
                self.assertEqual(done.returncode, 2)
                self.assertEqual(done.stdout, "")
                self.assertEqual(done.stderr.count("\n"), 1, done.stderr)
                self.assertNotIn("Traceback", done.stderr)


    def test_row_field_of_the_wrong_type_is_one_line(self):
        self.use_fake_instances([self.entry()])
        for key in ("patch", "test_patch", "problem_statement"):
            with self.subTest(key):
                code, _, err = run_prefetch([ID], self.env, lambda iid: self.row(**{key: 3}), self.fake_run([]))
                self.assertEqual((code, err.count("\n")), (1, 1), err)
                self.assertIn(key, err)


class TestCollision(Fixture):
    def test_duplicate_instance_id_is_refused_by_both_scripts(self):
        self.use_fake_instances([self.entry(), self.entry()])
        assert_refused(self, *run_prefetch([], self.env))
        assert_refused(self, *run_verify([str(self.work()), ID], self.env, self.scoring_runner))

    def test_id_in_both_lists_is_refused(self):
        self.make_cache(row=self.row(PASS_TO_PASS=json.dumps(FAIL)))
        assert_refused(self, *run_verify([str(self.work()), ID], self.env, self.scoring_runner))

    def test_cut_ids_sharing_a_prefix_are_counted_apart(self):
        cut = ["tests/test_mod.py::test_ok[a", "tests/test_mod.py::test_ok[b"]
        self.make_cache(row=self.row(PASS_TO_PASS=json.dumps(cut)))

        def runner(python, copy, source, files, tmp):
            return {FAIL[0]: "passed", "tests/test_mod.py::test_ok[a]": "passed",
                    "tests/test_mod.py::test_ok[b]": "failed"}

        code, out, _ = run_verify([str(self.work(src=FIXED_SRC)), ID], self.env, runner)
        self.assertEqual(code, 0)
        self.assertIn("FAIL_TO_PASS 1/1 PASS_TO_PASS 1/2", out)
        self.assertIn("resolved=no", out)


class TestBareNames(Fixture):
    """sympy rows name tests by function only: the test patch's test files run and a name matches its node ids."""

    def bare_row(self, pass_):
        return self.row(FAIL_TO_PASS=json.dumps(["test_fixed"]), PASS_TO_PASS=json.dumps(pass_))

    def test_bare_names_count_the_test_patch_files(self):
        self.make_cache(row=self.bare_row(["test_ok", "[100%]"]))
        seen = []

        def runner(python, copy, source, files, tmp):
            seen.append(files)
            return self.scoring_runner(python, copy, source, files, tmp)

        code, out, _ = run_verify([str(self.work(src=FIXED_SRC)), ID], self.env, runner)
        self.assertEqual(code, 0)
        self.assertIn(f"{ID} resolved=yes FAIL_TO_PASS 1/1 PASS_TO_PASS 1/1", out)
        self.assertEqual(seen, [["tests/test_mod.py"]])
        code, out, err = run_verify([str(self.work()), ID], self.env, self.scoring_runner)
        self.assertIn(f"{ID} resolved=no FAIL_TO_PASS 0/1 PASS_TO_PASS 1/1", out)
        self.assertIn("FAIL test_fixed", err)

    def test_a_bare_name_needs_every_parametrized_node_to_pass(self):
        self.make_cache(row=self.bare_row(["test_ok"]))

        def runner(python, copy, source, files, tmp):
            return {"tests/test_mod.py::test_fixed": "passed", "tests/test_mod.py::test_ok[a]": "passed",
                    "tests/test_mod.py::test_ok[b]": "failed", "tests/test_mod.py::test_ok_more": "passed"}

        code, out, _ = run_verify([str(self.work(src=FIXED_SRC)), ID], self.env, runner)
        self.assertEqual(code, 0)
        self.assertIn("FAIL_TO_PASS 1/1 PASS_TO_PASS 0/1", out)

    def test_a_bare_name_with_no_node_fails(self):
        self.make_cache(row=self.bare_row(["test_gone"]))
        code, out, _ = run_verify([str(self.work(src=FIXED_SRC)), ID], self.env, self.scoring_runner)
        self.assertIn("PASS_TO_PASS 0/1", out)


class TestOneBadPart(Fixture):
    def test_failed_instance_is_named_and_others_are_filled(self):
        other = "demo__demo-2"
        self.use_fake_instances([self.entry(), self.entry(id=other)])

        def fetch(iid):
            if iid == ID:
                raise ValueError("the dataset row is broken")
            return self.row(instance_id=iid)

        code, _, err = run_prefetch([], self.env, fetch, self.fake_run([]))
        self.assertEqual(code, 1)
        self.assertIn(ID, err)
        self.assertNotIn(other, err)
        data = self.cache / "swe-verified" / "_data"
        self.assertFalse((data / ID / prefetch.READY).exists())
        self.assertTrue((data / other / prefetch.READY).exists())


class TestRecount(Fixture):
    @staticmethod
    def recount(row):
        """Counts the id lists with separate code: JSON text or lists; PASS_TO_PASS keeps entries with '::', or
        plain function names when FAIL_TO_PASS has no '::' (sympy rows)."""
        fail = as_list(row["FAIL_TO_PASS"])
        if any("::" in x for x in fail):
            return fail, [x for x in as_list(row["PASS_TO_PASS"]) if "::" in x]
        return fail, [x for x in as_list(row["PASS_TO_PASS"]) if re.fullmatch(r"[A-Za-z_]\w*", x)]

    def check(self, row, entry, cache_dir, work):
        fail, pass_ = self.recount(row)
        code, out, _ = run_verify([str(work), entry["id"]], {"HERD_BENCH_CACHE": str(cache_dir)},
                                  lambda *args: {x: "passed" for x in fail + pass_})
        self.assertEqual(code, 0)
        self.assertIn(f"FAIL_TO_PASS {len(fail)}/{len(fail)} PASS_TO_PASS {len(pass_)}/{len(pass_)}", out)

    def test_generated_rows_recount_to_the_printed_totals(self):
        rows = [self.row(FAIL_TO_PASS=json.dumps(FAIL + ["tests/test_mod.py::test_fixed2"]),
                         PASS_TO_PASS=json.dumps(PASS + ["[100%]", "junk"])),
                self.row(FAIL_TO_PASS=FAIL, PASS_TO_PASS=PASS)]
        for row in rows:
            with self.subTest(row["PASS_TO_PASS"]):
                self.make_cache(row=row)
                self.check(row, self.entry(), self.cache, self.work())
                shutil.rmtree(self.cache)
                self.cache.mkdir()

    @needs_cache
    def test_real_rows_recount_to_the_printed_totals(self):
        for iid, entry in ENTRIES.items():
            with self.subTest(iid):
                row = json.loads((REAL_ROOT / "_data" / iid / "swe_row.json").read_bytes())
                self.check(row, entry, REAL_CACHE, REAL_ROOT / iid)


class TestRefusal(Fixture):
    def test_committed_uncommitted_and_edited_test_works_are_accepted(self):
        self.make_cache()
        works = {
            "committed fix": self.work(src=FIXED_SRC, commit=True),
            "uncommitted fix": self.work(src=FIXED_SRC),
            "edited test file": self.work(src=FIXED_SRC, tests="def test_ok():\n    pass\n"),
        }
        for name, work in works.items():
            with self.subTest(name):
                code, out, _ = run_verify([str(work), ID], self.env, self.scoring_runner)
                self.assertEqual(code, 0)
                self.assertIn(f"{ID} resolved=yes", out)

    def test_base_work_is_scored_no(self):
        self.make_cache()
        code, out, _ = run_verify([str(self.work()), ID], self.env, self.scoring_runner)
        self.assertEqual(code, 0)
        self.assertIn(f"{ID} resolved=no", out)

    def test_unusable_cache_is_refused(self):
        self.make_cache(ready=False)
        assert_refused(self, *run_verify([str(self.work()), ID], self.env, self.scoring_runner))
        shutil.rmtree(self.cache)
        self.cache.mkdir()
        self.make_cache(row=self.row(base_commit="1" * 40))
        assert_refused(self, *run_verify([str(self.work()), ID], self.env, self.scoring_runner))


class TestOtherReading(Fixture):
    def test_lists_as_json_text_or_plain_lists_count_the_same(self):
        for fail, pass_ in ((json.dumps(FAIL), json.dumps(PASS)), (FAIL, PASS)):
            with self.subTest(type(fail).__name__):
                self.make_cache(row=self.row(FAIL_TO_PASS=fail, PASS_TO_PASS=pass_))
                code, out, _ = run_verify([str(self.work(src=FIXED_SRC)), ID], self.env, self.scoring_runner)
                self.assertEqual(code, 0)
                self.assertIn("FAIL_TO_PASS 1/1 PASS_TO_PASS 1/1", out)
                self.assertIn(f"{ID} resolved=yes", out)
                shutil.rmtree(self.cache)
                self.cache.mkdir()

    def test_junk_entries_without_a_node_id_are_not_counted(self):
        self.make_cache(row=self.row(PASS_TO_PASS=json.dumps(PASS + ["[100%]", "junk"])))
        code, out, _ = run_verify([str(self.work(src=FIXED_SRC)), ID], self.env, self.scoring_runner)
        self.assertEqual(code, 0)
        self.assertIn("PASS_TO_PASS 1/1", out)

    def test_an_unlisted_id_is_refused(self):
        self.make_cache()
        assert_refused(self, *run_verify([str(self.work()), "pallets__flask-9999"], self.env, self.scoring_runner))

    def test_a_deleted_test_file_is_restored_before_scoring(self):
        self.make_cache()
        work = self.work(src=FIXED_SRC)
        (work / "tests/test_mod.py").unlink()
        code, out, _ = run_verify([str(work), ID], self.env, self.scoring_runner)
        self.assertEqual(code, 0)
        self.assertIn(f"{ID} resolved=yes", out)


if __name__ == "__main__":
    unittest.main()
