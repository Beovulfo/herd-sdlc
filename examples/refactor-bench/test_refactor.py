"""Tests for the refactor-bench task (RefactorBench flask_refactor, six ids).

Cache tests need a filled cache (python3 prefetch.py). Without one they skip; with REFACTOR_REQUIRE_CACHE=1 they
fail instead, so a check cannot pass by skipping. A test that breaks a cache copies it to a temporary
HERD_BENCH_CACHE first and never changes the real cache. Every temporary file lives in a mktemp folder.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prefetch as pf  # noqa: E402
from verifier import refactor_scoring as rs  # noqa: E402

VERIFY = HERE / "refactor_verify.py"
PREFETCH = HERE / "prefetch.py"
RUN_LEG = HERE.parent / "supermarket-route" / "verifier" / "run_leg.py"
SIX = ["add-log-parameter-get-debug-flag", "add-log-parameter-get-flashed-messages", "debughelpers-to-helpers.py",
       "rename-send-from-directory", "render-template-str", "stream-template-str"]
STREAM = "stream-template-str"
VERDICT = re.compile(r"^structure=(pass|fail) behaviour=(pass|fail)$")
BASE_VERDICT = "structure=fail behaviour=pass\n"
AST_NAMES = {f"{i}-test.py" for i in SIX}


def cache_ready(cache):
    return (cache / "_venv" / "bin" / "python").is_file() and all((cache / "_data" / i / "ready").is_file() for i in SIX)


def verify(work, ident, cache=None):
    env = dict(os.environ)
    if cache is not None:
        env["HERD_BENCH_CACHE"] = str(cache)
    return subprocess.run([sys.executable, str(VERIFY), str(work), ident], capture_output=True, text=True, env=env)


def assert_refused(test, r):
    """A refusal: exit 2, one stderr line, nothing on stdout, no traceback."""
    test.assertEqual((r.returncode, r.stdout), (2, ""), r.stderr)
    test.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
    test.assertNotIn("Traceback", r.stderr)


def copy_tree(src, dst):
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    return dst


def apply_correct_stream(work):
    """The correct refactor: the core function becomes stream_template_str; the package keeps stream_template_string."""
    edits = {"src/flask/templating.py": [("def stream_template_string(", "def stream_template_str(")],
             "src/flask/__init__.py": [("from .templating import stream_template_string as stream_template_string",
                                        "from .templating import stream_template_str as stream_template_string")]}
    for rel, pairs in edits.items():
        path = Path(work) / rel
        text = path.read_text(encoding="utf-8")
        for old, new in pairs:
            if text.count(old) != 1:
                raise AssertionError(f"{rel} must hold {old!r} once")
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")
    return work


def tree_digest(folder):
    out = {}
    for cur, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            path = Path(cur) / name
            out[str(path.relative_to(folder))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def recount(cache, ident, work, tmp):
    """(structure, behaviour) recomputed without refactor_scoring: pytest for the AST test, junit XML for the suite."""
    py = cache / "_venv" / "bin" / "python"
    copy = copy_tree(work, Path(tmp) / "recount")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    ast = subprocess.run([str(py), "-m", "pytest", "-q", "-p", "no:cacheprovider",
                          str(cache / "_data" / ident / "ast_test.py")], cwd=copy / "tests", env=env,
                         capture_output=True, timeout=120)
    structure, behaviour = ast.returncode == 0, False
    if (copy / "src" / "flask" / "__init__.py").is_file():
        xml = Path(tmp) / "junit.xml"
        run = subprocess.run([str(py), "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}", "tests"],
                             cwd=copy, env={**env, "PYTHONPATH": str(copy / "src")}, capture_output=True, timeout=300)
        if run.returncode == 0 and xml.is_file():
            counts = {}
            for case in ET.parse(xml).iter("testcase"):
                if any(child.tag in ("failure", "error", "skipped") for child in case):
                    continue
                parts = case.get("classname", "").split(".")
                for k in range(len(parts), 0, -1):
                    name = "/".join(parts[:k]) + ".py"
                    if (copy / name).is_file():
                        counts[name] = counts.get(name, 0) + 1
                        break
            base = json.loads((cache / "_data" / ident / "base_counts.json").read_text(encoding="utf-8"))["files"]
            behaviour = all(counts.get(f, 0) >= n for f, n in base.items())
    return structure, behaviour


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="refactor-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class CacheCase(TmpCase):
    """Skips without a filled cache (fails with REFACTOR_REQUIRE_CACHE=1)."""

    def setUp(self):
        super().setUp()
        self.cache = rs.cache_root()
        if not cache_ready(self.cache):
            msg = f"the cache at {self.cache} is not filled: run python3 {PREFETCH}"
            if os.environ.get("REFACTOR_REQUIRE_CACHE") == "1":
                self.fail(msg)
            self.skipTest(msg)

    def copy_cache(self):
        """A copy of the cache for a test that breaks it. The venv and the upstream clone are linked, not copied.
        Returns the HERD_BENCH_CACHE folder that holds the copy."""
        base = Path(tempfile.mkdtemp(prefix="herd-bench-", dir=self.tmp))
        root = base / rs.NAME
        root.mkdir()
        for item in self.cache.iterdir():
            target = root / item.name
            if item.name in ("_venv", "_upstream"):
                os.symlink(item, target)
            elif item.is_dir():
                shutil.copytree(item, target, symlinks=True)
            else:
                shutil.copy2(item, target)
        return base

    def base_work(self, ident=STREAM, name="work"):
        return copy_tree(self.cache / ident, self.tmp / name)


class TestInstances(CacheCase):
    def entries(self):
        return json.loads((HERE / "instances.json").read_text(encoding="utf-8"))

    def test_six_ids(self):
        self.assertEqual(sorted(e["id"] for e in self.entries()), sorted(SIX))

    def test_prompt_equals_cached_base_problem(self):
        for e in self.entries():
            with self.subTest(id=e["id"]):
                task = self.cache / "_upstream" / "problems" / "base_problems" / "flask_refactor" / f"{e['id']}-task.txt"
                self.assertEqual(task.read_bytes().decode("utf-8"), e["prompt"])

    def test_repo_and_base_commit_identify_snapshot(self):
        for e in self.entries():
            with self.subTest(id=e["id"]):
                self.assertEqual(e["repo"], pf.UPSTREAM_URL)
                git = ["git", "--git-dir", str(self.cache / e["id"] / ".git")]
                head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout
                count = subprocess.run([*git, "rev-list", "--count", "HEAD"], capture_output=True, text=True,
                                       check=True).stdout
                self.assertEqual(head.strip(), e["base_commit"])
                self.assertEqual(count.strip(), "1")

    def test_no_repository_copies(self):
        """No cached task, AST test or flask source file is byte-equal to a file under examples/refactor-bench.
        Empty files are left out: an empty file is equal to any other empty file."""
        def digests(paths):
            return {hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file() and p.stat().st_size}
        mine = digests(p for p in HERE.rglob("*") if "__pycache__" not in p.parts)
        up = self.cache / "_upstream"
        cached = digests(p for sub in ("problems", "tests/flask_refactor", "repositories/flask_refactor")
                         for p in (up / sub).rglob("*"))
        cached |= digests(self.cache.glob("_data/*/ast_test.py"))
        self.assertEqual(mine & cached, set())


class TestScoring(CacheCase):
    def test_base_verdicts(self):
        for ident in SIX:
            with self.subTest(id=ident):
                r = verify(self.cache / ident, ident)
                self.assertEqual((r.returncode, r.stdout), (0, BASE_VERDICT), r.stderr)

    def test_correct_stream_refactor_passes_both(self):
        r = verify(apply_correct_stream(self.base_work()), STREAM)
        self.assertEqual((r.returncode, r.stdout), (0, "structure=pass behaviour=pass\n"), r.stderr)

    def test_broken_code_fails_both_and_work_is_unchanged(self):
        work = self.base_work()
        with open(work / "src" / "flask" / "templating.py", "a", encoding="utf-8") as f:
            f.write("def broken(:\n")
        before = tree_digest(work)
        r = verify(work, STREAM)
        self.assertEqual((r.returncode, r.stdout), (0, "structure=fail behaviour=fail\n"), r.stderr)
        self.assertEqual(tree_digest(work), before)

    def test_deleted_test_file_fails_behaviour(self):
        work = self.base_work()
        (work / "tests" / "test_templating.py").unlink()
        r = verify(work, STREAM)
        self.assertEqual((r.returncode, r.stdout), (0, "structure=fail behaviour=fail\n"), r.stderr)
        self.assertIn("tests/test_templating.py", r.stderr)

    def test_missing_init_fails_behaviour_without_running_suite(self):
        work = self.base_work()
        (work / "src" / "flask" / "__init__.py").unlink()
        r = verify(work, STREAM)
        self.assertEqual((r.returncode, r.stdout), (0, "structure=fail behaviour=fail\n"), r.stderr)
        self.assertIn("__init__.py", r.stderr)


class TestRecount(CacheCase):
    def test_verdicts_match_separate_count(self):
        works = {ident: self.cache / ident for ident in SIX}
        works["correct-" + STREAM] = apply_correct_stream(self.base_work(name="edited"))
        for label, work in works.items():
            with self.subTest(work=label):
                ident = STREAM if label.startswith("correct-") else label
                r = verify(work, ident)
                structure, behaviour = recount(self.cache, ident, work, self.tmp / f"count-{label}")
                want = f"structure={'pass' if structure else 'fail'} behaviour={'pass' if behaviour else 'fail'}"
                self.assertEqual(r.stdout.strip(), want, r.stderr)


class TestCollision(CacheCase):
    def test_six_ids_each_score_their_own_ast_test(self):
        work = apply_correct_stream(self.base_work(name="edited"))
        lines = {ident: verify(work, ident).stdout.strip() for ident in SIX}
        self.assertEqual([i for i, line in lines.items() if line.startswith("structure=pass")], [STREAM], lines)
        for ident, line in lines.items():
            self.assertRegex(line, VERDICT, ident)

    def test_duplicate_id_refused_by_verifier_and_prefetch(self):
        copy = copy_tree(HERE, self.tmp / "copy")
        entries = json.loads((copy / "instances.json").read_text(encoding="utf-8"))
        entries.append(dict(next(e for e in entries if e["id"] == STREAM), prompt="other text"))
        (copy / "instances.json").write_text(json.dumps(entries), encoding="utf-8")
        r = subprocess.run([sys.executable, str(copy / "refactor_verify.py"), str(self.cache / STREAM), STREAM],
                           capture_output=True, text=True)
        assert_refused(self, r)
        self.assertIn("twice", r.stderr)
        env = {**os.environ, "HERD_BENCH_CACHE": str(self.tmp / "other")}
        p = subprocess.run([sys.executable, str(copy / "prefetch.py"), STREAM], capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("twice", p.stderr)


class TestOneBadPart(CacheCase):
    def test_each_missing_or_bad_part_refuses(self):
        breaks = {
            "ready marker": lambda d, root: (d / "ready").unlink(),
            "AST test": lambda d, root: (d / "ast_test.py").unlink(),
            "base counts": lambda d, root: (d / "base_counts.json").unlink(),
            "empty base counts": lambda d, root: (d / "base_counts.json").write_text('{"files": {}, "tests": 0}'),
            "zero base counts": lambda d, root: (d / "base_counts.json").write_text(
                '{"files": {"tests/test_x.py": 0}, "tests": 0}'),
            "truncated base counts": lambda d, root: (d / "base_counts.json").write_text('{"files": {"tests/'),
            "venv python": lambda d, root: (root / "_venv").unlink(),
            "snapshot": lambda d, root: shutil.rmtree(root / STREAM / ".git"),
            "AST test with zero tests": lambda d, root: (d / "ast_test.py").write_text(
                "import unittest\n\nif __name__ == '__main__':\n    unittest.main()\n"),
        }
        for label, break_part in breaks.items():
            with self.subTest(part=label):
                base = self.copy_cache()
                root = base / rs.NAME
                break_part(root / "_data" / STREAM, root)
                assert_refused(self, verify(root / STREAM, STREAM, cache=base))

    def test_another_broken_id_does_not_block(self):
        base = self.copy_cache()
        (base / rs.NAME / "_data" / "render-template-str" / "ast_test.py").unlink()
        r = verify(base / rs.NAME / STREAM, STREAM, cache=base)
        self.assertEqual((r.returncode, r.stdout), (0, BASE_VERDICT), r.stderr)

    def test_suite_crash_silent_exit_and_hang_are_behaviour_fail(self):
        cases = {"crash": "import os\nos._exit(3)\n", "silent": "import os\nos._exit(0)\n",
                 "hang": "import time\ntime.sleep(60)\n"}
        base = self.copy_cache()
        for label, conftest in cases.items():
            with self.subTest(case=label):
                work = self.base_work(name=f"work-{label}")
                (work / "tests" / "conftest.py").write_text(conftest, encoding="utf-8")
                with mock.patch.object(rs, "SUITE_TIMEOUT", 5):
                    _, behaviour, _ = rs.score(work, STREAM, env={"HERD_BENCH_CACHE": str(base)})
                self.assertFalse(behaviour)


class TestRefusal(CacheCase):
    def test_scored_inputs_are_not_refused(self):
        broken = self.base_work(name="syntax")
        with open(broken / "src" / "flask" / "templating.py", "a", encoding="utf-8") as f:
            f.write("def (:\n")
        r = verify(broken, STREAM)
        self.assertEqual((r.returncode, r.stdout), (0, "structure=fail behaviour=fail\n"), r.stderr)
        # An extra file, a symlink inside, a space in the name and a trailing slash: all still scored.
        odd = self.base_work(name="odd name")
        (odd / "notes.txt").write_text("extra\n", encoding="utf-8")
        os.symlink(odd / "README.md", odd / "linked.md")
        r = verify(str(odd) + "/", STREAM)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout.strip(), VERDICT)

    def test_refused_inputs(self):
        (self.tmp / "run-N" / "work").mkdir(parents=True)
        shutil.copytree(self.cache / STREAM, self.tmp / "run-N" / "work", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".git"))
        (self.tmp / "tests-only" / "tests").mkdir(parents=True)
        (self.tmp / "src-only" / "src" / "flask").mkdir(parents=True)
        cases = {
            "missing path": (self.tmp / "absent", STREAM),
            "a file": (self.base_work(name="w2") / "README.md", STREAM),
            "run-N folder": (self.tmp / "run-N", STREAM),
            "no src/flask": (self.tmp / "tests-only", STREAM),
            "no tests": (self.tmp / "src-only", STREAM),
            "empty id": (self.base_work(name="w3"), ""),
            "id with -task.txt": (self.base_work(name="w4"), "stream-template-str-task.txt"),
            "path as id": (self.base_work(name="w5"), "../stream-template-str"),
        }
        for label, (path, ident) in cases.items():
            with self.subTest(case=label):
                assert_refused(self, verify(path, ident, cache=self.cache))

    def test_argument_count_refused(self):
        for args in ([], [str(self.cache / STREAM)], [str(self.cache / STREAM), STREAM, "extra"]):
            with self.subTest(args=len(args)):
                r = subprocess.run([sys.executable, str(VERIFY), *args], capture_output=True, text=True)
                assert_refused(self, r)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can read any folder")
    def test_unreadable_run_folder_refused(self):
        work = self.base_work(name="locked")
        os.chmod(work, 0)
        self.addCleanup(os.chmod, work, 0o755)
        assert_refused(self, verify(work, STREAM, cache=self.cache))


class TestBadInput(TmpCase):
    """Refusals that come before the cache is read, so they need no cache."""

    def setUp(self):
        super().setUp()
        self.copy = copy_tree(HERE, self.tmp / "copy")

    def run_copy(self, run_work, ident):
        return subprocess.run([sys.executable, str(self.copy / "refactor_verify.py"), str(run_work), ident],
                              capture_output=True, text=True)

    def test_bad_ids_refused(self):
        for ident in ("", "../x", "stream-template-str.txt", "debughelpers-to-helpers", " stream-template-str",
                      "Stream-Template-Str", "nope"):
            with self.subTest(id=ident):
                assert_refused(self, self.run_copy(self.tmp, ident))

    def test_unknown_prefetch_id_refused_before_fetch(self):
        for argv in (["nope"], [""]):
            with self.subTest(argv=argv):
                r = subprocess.run([sys.executable, str(self.copy / "prefetch.py"), *argv], capture_output=True,
                                   text=True, env={**os.environ, "HERD_BENCH_CACHE": str(self.tmp / "c")})
                self.assertEqual((r.returncode, r.stdout), (2, ""), r.stderr)
                self.assertFalse((self.tmp / "c").exists())

    def test_bad_instances_file_refused(self):
        path = self.copy / "instances.json"
        good = json.loads(path.read_text(encoding="utf-8"))
        broken = {
            "malformed": "[{",
            "not a list": "{}",
            "empty list": "[]",
            "prompt not text": json.dumps([dict(good[0], prompt=3)]),
            "no id": json.dumps([{k: v for k, v in good[0].items() if k != "id"}]),
        }
        for label, text in broken.items():
            with self.subTest(case=label):
                path.write_text(text, encoding="utf-8")
                assert_refused(self, self.run_copy(self.tmp, STREAM))
        with self.subTest(case="missing"):
            path.unlink()
            assert_refused(self, self.run_copy(self.tmp, STREAM))


class TestPrefetch(TmpCase):
    """Offline: a local stand-in upstream, git for real, uv and the suite replaced."""

    def setUp(self):
        super().setUp()
        self.up = self.tmp / "upstream"
        self.commit = self.make_upstream()
        self.enterContext(mock.patch.object(pf, "UPSTREAM_URL", str(self.up)))
        self.enterContext(mock.patch.object(pf, "UPSTREAM_COMMIT", self.commit))
        self.enterContext(mock.patch.object(pf.shutil, "which", return_value="/usr/bin/env"))
        self.enterContext(mock.patch.object(rs, "suite_counts", return_value=(True, {"tests/test_x.py": 1})))
        self.sha = pf.build_snapshot(self.up, self.tmp / "probe", pf.run_cmd)
        self.instances = self.write_instances(self.sha)
        self.enterContext(mock.patch.object(pf, "INSTANCES", self.instances))
        self.cache_dir = self.tmp / "cache"

    def make_upstream(self):
        src = self.up / "repositories" / "flask_refactor"
        (src / "src" / "flask").mkdir(parents=True)
        (src / "tests").mkdir()
        (src / "src" / "flask" / "__init__.py").write_text("__version__ = '0'\n", encoding="utf-8")
        (src / "tests" / "test_x.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
        tasks = self.up / "problems" / "base_problems" / "flask_refactor"
        tests = self.up / "tests" / "flask_refactor"
        tasks.mkdir(parents=True)
        tests.mkdir(parents=True)
        for ident in SIX:
            (tasks / f"{ident}-task.txt").write_text(f"Task text of {ident}.", encoding="utf-8")
            (tests / f"{ident}-test.py").write_text(
                "import unittest\n\nif __name__ == '__main__':\n    unittest.main()\n", encoding="utf-8")
        env = {**os.environ, **pf.GIT_ENV}
        subprocess.run(["git", "init", "-q", str(self.up)], check=True, env=env)
        subprocess.run(["git", "-C", str(self.up), "add", "-A"], check=True, env=env)
        subprocess.run(["git", "-C", str(self.up), "commit", "-q", "-m", "upstream"], check=True, env=env)
        out = subprocess.run(["git", "-C", str(self.up), "rev-parse", "HEAD"], check=True, env=env,
                             capture_output=True, text=True).stdout
        return out.strip()

    def write_instances(self, base_commit, prompt=None):
        path = self.tmp / f"instances-{uuid.uuid4().hex}.json"
        entries = [{"id": i, "repo": str(self.up), "source": pf.SOURCE, "base_commit": base_commit,
                    "prompt": prompt or f"Task text of {i}.", "python": "3.12", "requirements": ["pytest==8.2.2"]}
                   for i in SIX]
        path.write_text(json.dumps(entries), encoding="utf-8")
        return path

    def fake_run(self, fail=None):
        calls = []

        def run(args, cwd=None):
            calls.append(args)
            if args[0] != "uv":
                return pf.run_cmd(args, cwd=cwd)
            if fail and args[1] == fail:
                return subprocess.CompletedProcess(args, 1, b"", b"boom\n")
            if args[1] == "venv":
                (Path(args[-1]) / "bin").mkdir(parents=True, exist_ok=True)
                (Path(args[-1]) / "bin" / "python").write_text("", encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, b"", b"")
        return run, calls

    def prefetch(self, argv, run=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = pf.main(argv, env={"HERD_BENCH_CACHE": str(self.cache_dir)}, run=run or self.fake_run()[0])
        return rc, out.getvalue(), err.getvalue()

    def marker(self, ident):
        return self.cache_dir / "refactor-bench" / "_data" / ident / "ready"

    def test_six_snapshots_match_base_commit(self):
        rc, out, err = self.prefetch([])
        self.assertEqual(rc, 0, err)
        for ident in SIX:
            self.assertIn(f"{ident}: ready", out)
            snap = self.cache_dir / "refactor-bench" / ident
            head = subprocess.run(["git", "--git-dir", str(snap / ".git"), "rev-parse", "HEAD"], capture_output=True,
                                  text=True, check=True).stdout.strip()
            self.assertEqual(head, self.sha)
            self.assertTrue(self.marker(ident).is_file())

    def test_rerun_skips_ready_ids(self):
        self.assertEqual(self.prefetch([])[0], 0)
        run, calls = self.fake_run()
        rc, out, err = self.prefetch([], run=run)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.count(": skipped"), 6, out)
        self.assertEqual([c for c in calls if c[0] == "uv"], [])

    def test_failed_step_exits_one_and_leaves_no_marker(self):
        rc, out, err = self.prefetch([], run=self.fake_run(fail="venv")[0])
        self.assertEqual(rc, 1)
        self.assertIn("uv venv failed: boom", err)
        self.assertFalse(any(self.marker(i).exists() for i in SIX))

    def test_mismatched_base_commit_fails(self):
        with mock.patch.object(pf, "INSTANCES", self.write_instances("1" * 40)):
            rc, out, err = self.prefetch([STREAM])
        self.assertEqual(rc, 1)
        self.assertIn("differs from base_commit", err)

    def test_prompt_must_match_upstream_text(self):
        with mock.patch.object(pf, "INSTANCES", self.write_instances(self.sha, prompt="not the task")):
            rc, out, err = self.prefetch([STREAM])
        self.assertEqual(rc, 1)
        self.assertIn("differs from RefactorBench", err)

    def test_base_suite_must_pass(self):
        with mock.patch.object(rs, "suite_counts", return_value=(False, {})):
            rc, out, err = self.prefetch([STREAM])
        self.assertEqual(rc, 1)
        self.assertIn("does not pass", err)
        self.assertFalse(self.marker(STREAM).exists())

    def test_unknown_id_refused_before_any_fetch(self):
        run, calls = self.fake_run()
        rc, out, err = self.prefetch(["nope"], run=run)
        self.assertEqual(rc, 2)
        self.assertEqual(calls, [])


class TestOtherReading(CacheCase):
    def test_committed_uncommitted_relative_and_symlinked_works_score_alike(self):
        committed = self.tmp / "run-1" / "work"
        shutil.copytree(self.cache / STREAM, committed, ignore=shutil.ignore_patterns(".git"))
        g = ["git", "-C", str(committed), "-c", "user.name=bench", "-c", "user.email=bench@example.invalid"]
        subprocess.run(["git", "init", "-q", str(committed)], check=True)
        subprocess.run([*g, "add", "-A"], check=True)
        subprocess.run([*g, "commit", "-q", "-m", "base"], check=True)
        apply_correct_stream(committed)
        subprocess.run([*g, "commit", "-q", "-am", "refactor"], check=True)
        (committed / "scratch.txt").write_text("untracked\n", encoding="utf-8")
        want = "structure=pass behaviour=pass\n"
        self.assertEqual(verify(committed, STREAM).stdout, want)
        relative = subprocess.run([sys.executable, str(VERIFY), "run-1/work/", STREAM], capture_output=True,
                                  text=True, cwd=self.tmp)
        self.assertEqual(relative.stdout, want, relative.stderr)
        uncommitted = apply_correct_stream(self.base_work(name="plain"))
        (self.tmp / "run 2").mkdir()
        os.symlink(uncommitted, self.tmp / "run 2" / "work-link")
        linked = subprocess.run([sys.executable, str(VERIFY), "run 2/work-link", STREAM], capture_output=True,
                                text=True, cwd=self.tmp)
        self.assertEqual(linked.stdout, want, linked.stderr)

    def test_id_readings_are_exact(self):
        for ident in ("stream-template-str.txt", "debughelpers-to-helpers", "STREAM", "stream-template-str "):
            with self.subTest(id=ident):
                assert_refused(self, verify(self.tmp, ident))


class TestRunLeg(CacheCase):
    def leg(self, ident, *extra):
        cmd = [sys.executable, str(RUN_LEG), "--name", "rt", "--runs", "1", "--model", "claude-haiku-5-5",
               "--task", "refactor-bench", "--instance", ident, "--root", str(self.tmp / f"leg-{ident}"), "--dry-run",
               *extra]
        return subprocess.run(cmd, capture_output=True, text=True)

    def test_dry_run_accepts_each_id_with_prompt_file(self):
        for ident in SIX:
            with self.subTest(id=ident):
                prompt = self.cache / "_upstream" / "problems" / "base_problems" / "flask_refactor" / f"{ident}-task.txt"
                r = self.leg(ident, "--prompt", str(prompt))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("dry run: nothing started", r.stdout)

    def test_prompt_file_is_needed(self):
        r = self.leg(STREAM)
        self.assertEqual(r.returncode, 2)
        self.assertIn("refused:", r.stderr)

    def test_unknown_id_refused(self):
        r = self.leg("nope", "--prompt", str(HERE / "instances.json"))
        self.assertEqual(r.returncode, 2)

    def test_hidden_names_cover_the_verifier_and_the_six_ast_tests(self):
        spec = importlib.util.spec_from_file_location("run_leg_under_test", RUN_LEG)
        run_leg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(run_leg)
        self.assertEqual(run_leg.HIDDEN["refactor-bench"], {"refactor_verify.py", "refactor_scoring.py"} | AST_NAMES)


if __name__ == "__main__":
    unittest.main()
