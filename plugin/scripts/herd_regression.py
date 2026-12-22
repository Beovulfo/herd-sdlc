"""Baseline-aware regression checks. Reports are read from a fresh file, never from stdout."""
import concurrent.futures
import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import herd_detect

DEFAULT_TIMEOUT = 600  # s: Herd's own 900-test suite took about 300 s at done with 6 eval runs at once
INIT_BUDGET = 60  # s: `herd init` waits this long for a suite it cannot select from; `herd done` takes a slower one
REPORT_ENV = "HERD_REGRESSION_REPORT"


def plan(root):  # noqa: C901
    root = Path(root)
    config = root / "herd.toml"
    project = tomllib.loads(config.read_text()) if config.exists() else {}
    cfg = project.get("regression", {})
    if not isinstance(cfg, dict) or set(cfg) - {"command", "timeout_s", "enabled", "parallel"}:
        raise ValueError("herd.toml: [regression] accepts command, timeout_s, enabled and parallel")
    if type(cfg.get("parallel", True)) is not bool:
        raise ValueError("herd.toml: [regression] parallel must be boolean")
    enabled, timeout = cfg.get("enabled", True), cfg.get("timeout_s", DEFAULT_TIMEOUT)
    if type(enabled) is not bool or type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("herd.toml: [regression] enabled must be boolean and timeout_s an integer 1..3600")
    command = cfg.get("command")
    if command is not None and (not isinstance(command, str) or not command.strip()):
        raise ValueError("herd.toml: [regression] command must be a nonempty shell command")
    if not enabled:
        return {"status": "not-checked", "reason": "disabled in herd.toml at init"}
    if command:
        return {"command": command, "timeout_s": timeout, "format": "junit"}
    test = project.get("test")
    if test is not None:
        command = test.get("command") if isinstance(test, dict) else None
        if not isinstance(command, str) or not command.strip():
            raise ValueError("herd.toml: [test] command must be a nonempty string")
        if any(Path(word).name == "pytest" for word in shlex.split(command)):
            return {"command": command + ' --junitxml="$HERD_REGRESSION_REPORT"',
                    "timeout_s": timeout, "format": "junit"}
        return {"status": "not-checked", "reason": "set [regression] command for a per-test report from " + command}
    found = herd_detect.detect(root)
    python = next((p for p in found if p["type"] == "python"), None)
    # A convention alone is insufficient: avoid invoking pytest on a project with no tests.
    tests = root / "tests"
    files = list(tests.rglob("test*.py")) if tests.is_dir() else []
    if python and (files or any(root.glob("test_*.py"))):
        return {"command": python["test"] + ' --junitxml="$HERD_REGRESSION_REPORT"', "timeout_s": timeout,
                "format": "junit"} | ({"select": "pytest"} if python["test"] == "pytest" else {})
    if (tests / "__init__.py").is_file() and files:
        serial = "" if cfg.get("parallel", True) else "HERD_REGRESSION_JOBS=1 "  # one process, as before 0.24.10
        return {"command": serial + shlex.join([sys.executable, str(Path(__file__).resolve()), "--unittest"]),
                "timeout_s": timeout, "format": "json", "select": "unittest"}
    candidates = ", ".join(p["test"] for p in found if p["test"])
    return {"status": "not-checked", "reason": ("no automatic per-test report adapter for " + candidates
                                                if candidates else "no supported existing suite discovered")}


def _junit(path):  # noqa: C901
    tree = ET.parse(path).getroot()
    if tree.tag not in ("testsuite", "testsuites"):
        raise ValueError("not a JUnit report")
    results = {}
    for case in tree.iter("testcase"):
        name = case.get("name")
        if not name:
            raise ValueError("unnamed test case")
        key = "::".join(filter(None, (case.get("classname"), name)))
        if key in results:
            raise ValueError(f"duplicate test ID: {key}")
        results[key] = ("failed" if case.find("failure") is not None or case.find("error") is not None
                        else "skipped" if case.find("skipped") is not None else "passed")
    # Validate report totals wherever the producer declares them. Nested suites aggregate their children.
    for suite in tree.iter():
        if suite.tag not in ("testsuite", "testsuites"):
            continue
        cases = list(suite.iter("testcase"))
        # pytest counts each error, but gives one case to a file that failed to load twice (as a module and for its
        # doctests), so its totals may exceed the cases by exactly those extra errors
        extra = sum(max(0, len(c.findall("error")) - 1) for c in cases)
        for attr, count in (("tests", len(cases)),
                            ("failures", sum(c.find("failure") is not None for c in cases)),
                            ("errors", sum(c.find("error") is not None for c in cases)),
                            ("skipped", sum(c.find("skipped") is not None for c in cases))):
            also = count + (extra if attr in ("tests", "errors") else 0)
            if attr in suite.attrib and int(suite.attrib[attr]) not in (count, also):
                raise ValueError(f"incomplete JUnit report ({attr} count)")
    return results


def _read_report(path, fmt):
    results = _junit(path) if fmt == "junit" else json.loads(path.read_text())
    if not isinstance(results, dict) or not results or any(
            not isinstance(k, str) or not k or v not in ("passed", "failed", "skipped")
            for k, v in results.items()):
        raise ValueError("no complete per-test results")
    return results


def _plain(results, root):
    """The same results with the checkout's own path taken out of the test ids: a parameter built from `__file__` holds
    it, so the test looked missing on the start commit's checkout (requests-5414 on 0.24.15)."""
    for path in sorted({os.path.realpath(root), os.path.abspath(root)}, key=len, reverse=True):
        if len(path) > 1:
            results = {k.replace(path, "<checkout>"): v for k, v in results.items()}
    return results


KILL = getattr(signal, "SIGKILL", signal.SIGTERM)  # Windows has no SIGKILL


def kill_group(proc, sig=KILL):
    """Signal a process started with start_new_session=True and the rest of its group (children it left too). On
    Windows, with no process groups, only the process itself is stopped."""
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, sig)
        else:
            proc.kill() if sig != signal.SIGTERM else proc.terminate()
    except (ProcessLookupError, PermissionError):
        pass


def run(root, spec, timeout=None, env=None):  # noqa: C901
    """Run the frozen command, bound the whole process group, and reject incomplete reports."""
    if spec.get("status") == "not-checked":
        return spec
    budget = min(spec["timeout_s"], timeout) if timeout is not None else spec["timeout_s"]
    with tempfile.TemporaryDirectory(prefix="herd-regression-") as tmp:
        report = Path(tmp) / "report"
        env = dict(env or os.environ, **{REPORT_ENV: str(report), "PYTHONDONTWRITEBYTECODE": "1"})
        try:
            with (Path(tmp) / "output").open("wb") as out:
                proc = subprocess.Popen(spec["command"], shell=True, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                        stderr=subprocess.STDOUT, start_new_session=os.name == "posix")
                try:
                    code = proc.wait(timeout=budget)
                except subprocess.TimeoutExpired:
                    kill_group(proc)
                    proc.wait()
                    return {"status": "unavailable", "reason": f"suite timed out after {budget:g}s", "timed_out": budget}
            if code == 2 and spec.get("select") == "pytest":  # pytest: interrupted, as by an error during collection
                return {"status": "unavailable", "stopped": True,
                        "reason": "suite report unavailable: suite exited 2 (not a completed test run)"}
            if code not in (0, 1):
                raise ValueError(f"suite exited {code} (not a completed test run)")
            results = _read_report(report, spec["format"])
            if (code == 0) != ("failed" not in results.values()):
                raise ValueError("suite exit code disagrees with report")
        except (OSError, ValueError, ET.ParseError) as e:
            return {"status": "unavailable", "reason": f"suite report unavailable: {e}"}
        return {"status": "recorded", "tests": _plain(results, root)}


def baseline(root, timeout=None):
    spec = plan(root)
    return spec if spec.get("status") == "not-checked" else {"spec": spec, **run(root, spec, timeout)}


def over_budget(record, budget):
    """True when only the init budget stopped the baseline: the suite's own timeout_s is longer, so `herd done` can
    take it from the start commit."""
    return (record.get("status") == "unavailable" and record.get("timed_out") == budget
            and record["spec"]["timeout_s"] > budget)


def fingerprint(root):
    """What the suite sees: every file git would show in the repository (tracked and untracked, not ignored), outside
    the project's own .herd folder, with its mode and its content's blob id, hashed into one string; None when that cannot
    be told for sure (no git, a submodule, an assume-unchanged or skip-worktree file, a changed entry that is not a
    regular file). A commit of the same files
    keeps it, so `herd done` after `git commit` can reuse a passing suite run instead of repeating it.
    ponytail: ignored files are not in it, as they are not in the start commit's run either."""
    git = ["git", "--no-optional-locks"]
    try:  # the whole repository, from its top: a project in a subfolder can read its siblings
        where = subprocess.run(git + ["rev-parse", "--show-toplevel", "--show-prefix"], cwd=root, capture_output=True,
                               timeout=60)
        top, prefix = (where.stdout.decode(errors="surrogateescape").split("\n") + ["", ""])[:2]
        if where.returncode or not top:
            return None
        flags = subprocess.run(git + ["ls-files", "-v", "-z"], cwd=top, capture_output=True, timeout=60)
        if flags.returncode or any(e[:1].islower() or e[:1] == b"S" for e in flags.stdout.split(b"\0") if e):
            return None  # assume-unchanged or skip-worktree: --modified does not see an edit to such a file
        index = subprocess.run(git + ["ls-files", "-s", "-z"], cwd=top, capture_output=True, timeout=60)
        changed = subprocess.run(git + ["ls-files", "-z", "--modified", "--deleted", "--others", "--exclude-standard"],
                                 cwd=top, capture_output=True, timeout=60)
        entries = None if index.returncode or changed.returncode else _index_entries(index.stdout)
        if entries is None or not _worktree_entries(top, entries, {p for p in changed.stdout.split(b"\0") if p}):
            return None
    except (OSError, subprocess.TimeoutExpired):
        return None
    digest, own = hashlib.sha256(), os.fsencode(prefix + ".herd/")
    for path in sorted(p for p in entries if not p.startswith(own)):
        digest.update(path + b"\0" + entries[path] + b"\n")
    return digest.hexdigest()


def _index_entries(listing):
    """{path: mode and blob id} from `git ls-files -s -z`, or None when the index holds a submodule (its own changes
    are in neither list)."""
    entries = {}
    for entry in listing.split(b"\0"):
        if b"\t" in entry:
            meta, path = entry.split(b"\t", 1)
            mode, blob = meta.split()[:2]
            if mode == b"160000":
                return None
            entries[path] = mode + b" " + blob
    return entries


def _worktree_entries(root, entries, changed):
    """Put the changed paths' current mode and blob id into `entries` (a deleted one leaves); False when one is not a
    regular file or git cannot hash them."""
    hashed = []
    for path in changed:
        full = Path(root) / os.fsdecode(path)
        if not os.path.lexists(full):
            entries.pop(path, None)
        elif full.is_symlink() or not full.is_file():
            return False
        else:
            hashed.append(path)
    if not hashed:
        return True
    ids = subprocess.run(["git", "--no-optional-locks", "hash-object", "--stdin-paths"], cwd=root, capture_output=True,
                         timeout=120, input=b"\n".join(hashed) + b"\n")
    if ids.returncode or len(ids.stdout.split()) != len(hashed):
        return False
    for path, blob in zip(hashed, ids.stdout.split()):
        mode = b"100755" if os.access(Path(root) / os.fsdecode(path), os.X_OK) else b"100644"
        entries[path] = mode + b" " + blob
    return True


def snapshot(root, head):
    """The commit the lazy baseline runs on at `herd done`: the start commit with the tracked changes present at init
    (`git stash create`, which touches neither the working tree nor the stash list), or the start commit itself.
    ponytail: untracked files present at init are not in it."""
    p = subprocess.run(["git", "stash", "create"], cwd=root, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else head


@contextlib.contextmanager
def worktree(root, commit):
    """A temporary checkout of `commit`, removed afterwards: the folder that matches `root` in it, or None when git
    cannot make one (`worktree.failed` then says why). A git worktree when git can add one; else, as under Claude
    Code's sandbox, which denies writes in .git (0.24.7 smoke), `git archive` extracted into a temporary folder and
    committed there as a fresh repository, so tests that read git still find one."""
    prefix = subprocess.run(["git", "rev-parse", "--show-prefix"], cwd=root, capture_output=True, text=True)
    with tempfile.TemporaryDirectory(prefix="herd-baseline-") as tmp:
        wt = Path(tmp) / "start"
        add = subprocess.run(["git", "worktree", "add", "--detach", "-q", str(wt), commit], cwd=root,
                             capture_output=True, text=True)
        if prefix.returncode:
            worktree.failed = prefix.stderr.strip()[:200]
            yield None
            return
        if not add.returncode:
            try:
                yield wt / prefix.stdout.strip()
            finally:
                subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=root, capture_output=True)
            return
        why = _archive(root, commit, wt)
        if why:
            worktree.failed = f"git worktree add: {add.stderr.strip()[:200]}; git archive: {why}"
            yield None
            return
        yield wt / prefix.stdout.strip()


worktree.failed = ""


def _archive(root, commit, dest):
    """Extract `commit` into `dest` with `git archive` and commit it there as a new repository; why not, or ""."""
    dest.mkdir()
    with tempfile.TemporaryFile() as tar:
        p = subprocess.run(["git", "archive", "--format=tar", commit], cwd=root, stdout=tar, stderr=subprocess.PIPE)
        if p.returncode:
            return p.stderr.decode(errors="replace").strip()[:200]
        tar.seek(0)
        try:
            with tarfile.open(fileobj=tar) as archive:
                archive.extractall(dest, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
        except (OSError, tarfile.TarError) as e:
            return f"extracting: {e}"[:200]
    git = ["git", "-c", "user.email=herd@localhost", "-c", "user.name=herd", "-c", "commit.gpgsign=false"]
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "start", "--allow-empty", "--no-verify"]):
        if subprocess.run(git + cmd, cwd=dest, capture_output=True).returncode:
            break  # a tree without git history is still the start code
    return ""


def start_env(cwd):
    """The environment for a run on the start commit: the worktree's own code first on PYTHONPATH (its root and src/),
    ahead of an editable install that points at the modified checkout."""
    paths = [str(cwd)] + ([str(cwd / "src")] if (cwd / "src").is_dir() else [])
    old = os.environ.get("PYTHONPATH")
    return dict(os.environ, PYTHONPATH=os.pathsep.join(paths + ([old] if old else [])))


def rebuild(root, record, head, timeout=None, when="at herd done"):
    """The baseline again, when the one taken at init is unavailable (a timeout on a loaded machine, say): the frozen
    command run in a temporary worktree of the task's start commit, so it never comes from modified code. The
    record, marked rebuilt, or None when it cannot be tried (no spec or start commit, git cannot add the worktree).
    ponytail: uncommitted changes present at init are not in the start commit (a background baseline passes the
    `snapshot` commit, which has them)."""
    spec = (record or {}).get("spec")
    if not spec or not head:
        return None
    with worktree(root, head) as cwd:
        if cwd is None:
            return None
        result = run(cwd, spec, timeout, env=start_env(cwd))
    return {"spec": spec, **result, "rebuilt": f"{when}, from start commit {head[:12]}"}


# --- The lazy baseline (0.24.7) ---------------------------------------------------------------------------------
# A suite Herd can select single tests from (the unittest adapter, plain pytest) is not run at `herd init`. At
# `herd done` it runs once on the current checkout; then, in a temporary worktree of the start commit, Herd lists
# the tests there (collection only, no run) and runs only those that do not pass now: failed, skipped or gone. A
# test that passed at start and does not pass now is a regression, as with a baseline taken at init. Any other
# suite keeps its baseline at init, up to INIT_BUDGET; a slower one is taken at `herd done` from the start commit
# (`rebuild`). Nothing runs in the background: under Claude Code's macOS sandbox a detached process could not
# rename its result file into place, and died (0.24.6 smoke).

SELECT_MAX = 200  # more tests to look up than this: the whole suite on the start commit is no slower


def lazy(root, head):
    """The record `herd init` keeps for a selectable suite (no run): the spec and the start commit, with the tracked
    changes present at init (`snapshot`). None when the suite is not selectable or there is no commit."""
    spec = plan(root)
    if spec.get("status") == "not-checked" or not spec.get("select") or not head:
        return None
    return {"spec": spec, "status": "lazy", "commit": snapshot(root, head)}


def mangle(nodeid):
    """A pytest node id as its JUnit report key (pytest's junitxml mangle_test_address)."""
    path, bracket, params = nodeid.partition("[")
    names = path.split("::")
    names[0] = names[0].replace("/", ".")
    names[0] = names[0][:-3] if names[0].endswith(".py") else names[0]
    names[-1] += bracket + params
    return "::".join(filter(None, (".".join(names[:-1]), names[-1])))


def collect(cwd, spec, timeout=None, env=None):
    """{report key: how to select it} for every test the suite has at `cwd`, collected without running; None when it
    cannot tell."""
    budget = min(spec["timeout_s"], timeout) if timeout is not None else spec["timeout_s"]
    with tempfile.TemporaryDirectory(prefix="herd-collect-") as tmp:
        report = Path(tmp) / "report"
        env = dict(env or os.environ, **{REPORT_ENV: str(report), "PYTHONDONTWRITEBYTECODE": "1"})
        if spec.get("select") == "unittest":
            cmd = spec["command"].replace(" --unittest", " --collect", 1)
        elif spec.get("select") == "pytest":
            cmd = "pytest --collect-only -q -p no:cacheprovider > \"$HERD_REGRESSION_REPORT\""
        else:
            return None
        try:
            p = subprocess.run(cmd, shell=True, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                               timeout=budget, start_new_session=os.name == "posix")
            if p.returncode:
                return None
            text = report.read_text()
        except (OSError, subprocess.TimeoutExpired):
            return None
    if spec["select"] == "unittest":
        ids = json.loads(text)
        return {i: i for i in ids} if isinstance(ids, list) and all(isinstance(i, str) for i in ids) else None
    nodes = [line.strip() for line in text.splitlines() if "::" in line and not line.startswith(" ")]
    if any(not (Path(cwd) / n.split("::")[0]).is_file() for n in nodes):
        return None  # ids relative to another rootdir: they would not select from here
    return _plain({mangle(n): n for n in nodes}, cwd) or None


def selected(spec, names):
    """The frozen command restricted to `names` (selectors from `collect`)."""
    if spec["select"] == "unittest":
        return dict(spec, command=spec["command"] + " " + shlex.join(names))
    return dict(spec, command='pytest -p no:cacheprovider --junitxml="$HERD_REGRESSION_REPORT" ' + shlex.join(names))


def at_start(root, record, now, timeout=None, partial=False):
    """The start commit's result for each test that does not pass now (failed, skipped or gone since start), as a
    baseline record: those tests only, run in a temporary worktree of the start commit, or the whole suite there
    when the tests cannot be listed or selected. partial: `now` holds only some test files, so only its own tests
    count and the whole suite is never run (unavailable instead)."""
    spec, commit = record["spec"], record.get("commit")
    full = f"the whole suite on start commit {str(commit)[:12]} at herd done"
    with worktree(root, commit) if commit else contextlib.nullcontext() as cwd:
        if cwd is None:
            return {"spec": spec, "status": "unavailable",
                    "reason": "git could not check out the start commit: " + worktree.failed}
        env = start_env(cwd)
        ids = collect(cwd, spec, timeout, env)
        known = set(ids or ()) & set(now)
        if ids is not None and len(known) * 2 >= len(now):  # most ids match: listing and report agree
            want = sorted(k for k in ids if now.get(k) != "passed" and (not partial or k in now))
            if not want:
                return {"spec": spec, "status": "recorded", "tests": {}, "how": f"all {len(ids)} start tests pass now"}
            if len(want) <= SELECT_MAX:
                got = run(cwd, selected(spec, [ids[k] for k in want]), timeout, env=env)
                if got.get("status") == "recorded" and set(want) <= set(got["tests"]):
                    return {"spec": spec, "status": "recorded", "tests": {k: got["tests"][k] for k in want},
                            "how": f"{len(want)} of {len(ids)} start tests rerun on start commit {commit[:12]}"}
        if partial:
            return {"spec": spec, "status": "unavailable", "reason": "the start tests could not be selected"}
        return {"spec": spec, **run(cwd, spec, timeout, env=env), "how": full}


def diff(base, now):
    """The regressions between two per-test results: a pass in `base` that does not pass now, and a test failing now
    that `base` did not have or skipped (issue #416). Failures already in `base` do not decide completion."""
    out = [f"existing test regressed: {name} ({now.get(name, 'missing')})"
           for name, old in sorted(base.items()) if old == "passed" and now.get(name) != "passed"]
    return out + [f"test newly failing: {name} ({'skipped at init' if name in base else 'not in the baseline'})"
                  for name, state in sorted(now.items()) if state == "failed" and base.get(name) in (None, "skipped")]


QUICK_BUDGET = 30  # s: the test files that name a changed file run first, within this; then the whole suite
QUICK_MAX = 8  # test files
QUICK_SIZE = 32_000  # bytes: a big test file is left to the suite
NOT_CODE = (".md", ".json", ".toml", ".yml", ".yaml", ".txt", ".cfg", ".ini", ".rst", ".csv")


def changed_since(root, commit):
    """The files that differ from `commit` now (committed, staged, unstaged or untracked), or [] when git cannot tell."""
    git = ["git", "--no-optional-locks"]
    diffed = subprocess.run(git + ["diff", "--name-only", "-z", commit], cwd=root, capture_output=True)
    new = subprocess.run(git + ["ls-files", "--others", "--exclude-standard", "-z"], cwd=root, capture_output=True)
    if diffed.returncode or new.returncode:
        return []
    return sorted({os.fsdecode(p) for p in (diffed.stdout + new.stdout).split(b"\0") if p})


def first_files(root, spec, changed):
    """The suite's small test files that name a changed docs or config file (its basename appears in their text),
    smallest first: the tests most likely to break on a change of that file (a version bump checked against the
    README, in the 0.24.10 smoke), run before the whole suite so such a regression refuses in seconds."""
    names = {Path(f).name for f in changed if f.lower().endswith(NOT_CODE) and not f.startswith(".herd/")}
    tests = Path(root) / "tests"
    if not names or spec.get("select") not in ("unittest", "pytest") or not tests.is_dir():
        return []
    found = []
    for f in sorted(tests.rglob("test*.py")):
        try:
            size = f.stat().st_size
            text = f.read_text(errors="replace") if size <= QUICK_SIZE else ""
        except OSError:
            continue
        if any(n in text for n in names):
            found.append((size, f.relative_to(root).as_posix()))
    picked = [f for _, f in sorted(found)[:QUICK_MAX]]
    return [f[:-3].replace("/", ".") for f in picked] if spec["select"] == "unittest" else picked


def check_first(root, record, timeout=None):
    """The test files `first_files` picks, on the current checkout, and the start commit for the ones that do not pass
    now: the regressions among them, or [] (then the whole suite decides as before; a run that cannot finish within
    QUICK_BUDGET is skipped)."""
    commit = record.get("commit")
    picked = first_files(root, record["spec"], changed_since(root, commit)) if commit else []
    listed = list((collect(root, record["spec"], QUICK_BUDGET) or {}).values()) if picked else []
    picked = [f for f in picked if any(i.startswith(f + ".") if record["spec"]["select"] == "unittest"
                                       else i.split("::")[0] == f for i in listed)]  # only files the suite runs
    if not picked:
        return [], None
    deadline, tests = time.monotonic() + min(QUICK_BUDGET, timeout or QUICK_BUDGET), {}
    for name in picked:  # one process each, as the whole suite runs a module alone before its failure counts
        left = deadline - time.monotonic()
        if left <= 0:
            break  # what ran so far still counts (herd-173 in the 0.24.11 smoke: a slow file ate the budget)
        one = run(root, selected(record["spec"], [name]), left)
        if one.get("status") == "recorded":
            tests.update(one["tests"])
    now = {"status": "recorded", "tests": tests}
    if all(v == "passed" for v in tests.values()):
        return [], None
    base = at_start(root, record, now["tests"], timeout, partial=True)
    if base.get("status") != "recorded":
        return [], None
    probs = diff(base["tests"], now["tests"])
    return probs, dict(now, baseline={"how": base.get("how"), "tests": base["tests"]}, first=picked)


def check_lazy(root, record, timeout=None):
    """`herd done` for a lazy baseline: the suite once on the current checkout, then the start commit only for the
    tests that do not pass now (`at_start`). The test files that name a changed docs or config file run first
    (`check_first`): a regression there refuses before the whole suite runs."""
    probs, early = check_first(root, record, timeout)
    if probs:
        return probs, early
    current = run(root, record["spec"], timeout)
    if current.get("stopped"):
        return check_by_file(root, record, current, timeout)
    if current["status"] != "recorded":
        return ["regression check unavailable: " + current["reason"]], current
    base = at_start(root, record, current["tests"], timeout)
    if base.get("stopped"):
        return check_by_file(root, record, base, timeout)
    if base.get("status") != "recorded":
        return ["regression baseline unavailable: " + describe(base)], dict(current, baseline=base)
    # A test missing from a partial base passes now, so diff reads a partial base as it reads a whole one.
    return diff(base["tests"], current["tests"]), dict(current, baseline={"how": base.get("how"), "tests": base["tests"]})


REGRESSED = re.compile(r"existing test regressed: (.+) \(failed\)")


def file_of(key, cwd):
    """The test file at `cwd` a JUnit key comes from (`tests.test_x.TestA::test_b` is in tests/test_x.py), or None."""
    parts = key.split("::", 1)[0].split(".")
    names = ("/".join(parts[:n]) + ".py" for n in range(len(parts), 0, -1))
    return next((f for f in names if (Path(cwd) / f).is_file()), None)


def rerun(cwd, spec, keys, timeout=None, env=None):
    """{key: outcome} of only the tests `keys` at `cwd`. When pytest cannot list the suite there, the test files the
    keys come from run by name, found from the keys: one denied file can stop every listing (`cert.pem`, sphinx-8595
    on the first 0.24.19 build). {} when it cannot tell."""
    ids = collect(cwd, spec, timeout, env)
    if ids is not None:
        names = [ids[k] for k in keys if k in ids]
    elif spec.get("select") == "pytest":
        names = sorted({f for f in (file_of(k, cwd) for k in keys) if f})
        names = names and ["--continue-on-collection-errors", *names]
    else:
        names = []
    got = run(cwd, selected(spec, names), timeout, env=env) if names else {}
    return {k: got["tests"][k] for k in keys if k in got["tests"]} if got.get("status") == "recorded" else {}


def finish(root, commit, cwd):
    """Put the task's changes on `cwd`, the temporary checkout of `commit` that matches `root`: every file git shows as
    changed since `commit` in the whole repository. False when git cannot tell them all or one cannot be read. A file the
    sandbox hides altogether looks deleted to git and to Herd, so it is left out: a test that needs it fails in the
    checkout too, and its refusal stays."""
    where = subprocess.run(["git", "rev-parse", "--show-toplevel", "--show-prefix"], cwd=root, capture_output=True, text=True)
    top, prefix = (where.stdout.split("\n") + ["", ""])[:2]
    if where.returncode or fingerprint(root) is None:  # a submodule or a hidden edit (skip-worktree)
        return False
    dest = Path(cwd).joinpath(*[".."] * len(Path(prefix).parts)).resolve()
    changed = [f for f in changed_since(top, commit) if not f.startswith(prefix + ".herd/")]
    try:
        for f in changed:
            old, new = dest / f, Path(top) / f
            if old.is_symlink() or old.exists():
                old.unlink()
            if os.path.lexists(new):
                old.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(new, old, follow_symlinks=False)
    except OSError:
        return False
    return bool(changed)  # none: a regression with no change is not explained


def only_in_this_folder(root, record, probs, timeout=None):
    """The tests among the refusals `probs` that fail because of where they run, not because of the change. The start
    commit runs in a temporary folder and the finished code in the project's, where a sandbox may deny a file the test
    reads (`.htpasswd`, sphinx-8595 on 0.24.17). So each regressed test runs again in a temporary checkout of the start
    commit with the task's changes on it, and then once more here. Only a test that passes there and still fails here is
    dropped: a real regression fails there too, and one that passes here now is flaky, which excuses nothing.
    ponytail: ignored files are not in the checkout, as they are not in the start commit's run either."""
    spec, commit = record["spec"], record.get("commit")
    keys = [m.group(1) for m in map(REGRESSED.fullmatch, probs) if m]
    if not keys or len(keys) > SELECT_MAX or not commit:
        return []
    with worktree(root, commit) as cwd:
        if cwd is None or not finish(root, commit, cwd):
            return []
        there = rerun(cwd, spec, keys, timeout, start_env(cwd))
    passed = [k for k in keys if there.get(k) == "passed"]
    here = rerun(root, spec, passed, timeout) if passed else {}
    return [k for k in passed if here.get(k) == "failed"]


ERROR_FILE = re.compile(r"^ERROR (\S+\.py)(?: - |$)")  # pytest's short summary: a file it could not load


def listed_files(cwd, spec, timeout=None, env=None):
    """The files pytest names when it lists the suite at `cwd`, going on after a collection error: those with tests
    and those it could not load. Empty when it cannot tell."""
    budget = min(spec["timeout_s"], timeout) if timeout is not None else spec["timeout_s"]
    try:
        p = subprocess.run("pytest --collect-only -q -p no:cacheprovider --continue-on-collection-errors", shell=True,
                           cwd=cwd, env=dict(env or os.environ, PYTHONDONTWRITEBYTECODE="1"), stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, errors="replace", timeout=budget,
                           start_new_session=os.name == "posix")
    except (OSError, subprocess.TimeoutExpired):
        return set()
    found = set()
    for line in p.stdout.splitlines():
        m = ERROR_FILE.match(line)
        name = m.group(1) if m else line.split("::")[0] if "::" in line and not line.startswith(" ") else ""
        if name and Path(name).name != "__init__.py" and (Path(cwd) / name).is_file():
            # pytest 7 reads a named __init__.py as its whole package, so every test under it would run twice
            found.add(name)
    return found


def check_by_file(root, record, stopped, timeout=None):
    """When pytest stops while it collects the suite (a file the sandbox will not let it read, a test module that
    needs a missing package: flask-5014 and sphinx-9367 on 0.24.15), it reports no test at all. Then the test files
    it can name on the current checkout or on the start commit run by name on both, past collection errors, and every
    test is compared as always. A file that loads at start and not now loses its passing tests, so it still refuses.
    No file named, or none of their tests passing at start, shows nothing: the refusal stays."""
    spec, commit = record["spec"], record.get("commit")

    def refused(why):
        reason = f"{stopped['reason']}; by file: {why}"
        return ["regression check unavailable: " + reason], dict(stopped, reason=reason)

    with worktree(root, commit) if commit else contextlib.nullcontext() as cwd:
        if cwd is None:
            return refused("git could not check out the start commit")
        env = start_env(cwd)
        files = sorted(listed_files(root, spec, timeout) | listed_files(cwd, spec, timeout, env))
        ran = []
        for where, extra in ((root, None), (cwd, env)):
            here = [f for f in files if (Path(where) / f).is_file()]
            if not here:
                return refused("pytest named no test file")
            ran.append(run(where, selected(spec, ["--continue-on-collection-errors", *here]), timeout, env=extra))
    now, base = ran
    for result, where in ((now, "now"), (base, "on the start commit")):
        if result.get("status") != "recorded":
            return refused(f"{result.get('reason')} {where}")
    if "passed" not in base["tests"].values():
        return refused("no test passes on the start commit")
    unloaded = [f for f in files if all(t["tests"].get(mangle(f)) == "failed" for t in ran)]
    how = (f"pytest stops while collecting the whole suite, so its {len(files)} test files ran by name here and on "
           f"start commit {commit[:12]}")
    if unloaded:
        how += (f"; not compared, as they load in neither: {', '.join(unloaded[:5])}"
                + (f" and {len(unloaded) - 5} more" if len(unloaded) > 5 else ""))
    return diff(base["tests"], now["tests"]), dict(now, baseline={"how": how, "tests": base["tests"]})


def describe(record):
    if not record:
        return "not checked (task predates regression baselines)"
    if record.get("status") == "lazy":
        return (f"taken at herd done: the suite runs once there, and only the tests that do not pass then are rerun "
                f"on start commit {record.get('commit', '')[:12]}")
    if record.get("status") != "recorded":
        return f'{record.get("status", "unavailable")} ({record.get("reason", "invalid baseline")})'
    counts = record["tests"].values()
    return f'{len(counts)} tests, {list(counts).count("passed")} passed at init'


def compare(root, record, timeout=None):
    """A baseline pass must still pass, and no test may newly fail: one absent from the baseline (a test collected
    only now, such as one registered conditionally or a new parameter) or skipped there (issue #416). Pre-existing
    failures do not decide completion."""
    if record is None or record.get("status") == "not-checked":
        return [], {"status": "not-checked", "reason": describe(record)}
    if record.get("status") != "recorded":
        return ["regression baseline unavailable: " + describe(record)], record
    current = run(root, record["spec"], timeout)
    if current["status"] != "recorded":
        return ["regression check unavailable: " + current["reason"]], current
    return diff(record["tests"], current["tests"]), current


class _Result(unittest.TextTestResult):
    """Report top-level unittest IDs, including failures from subtests."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.cases.setdefault(test.id(), "passed")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.cases[test.id()] = "failed"

    def addError(self, test, err):
        super().addError(test, err)
        self.cases[test.id()] = "failed"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        key = getattr(test, "test_case", test).id()
        if self.cases.get(key) != "failed":
            self.cases[key] = "skipped"

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.cases[test.id()] = "skipped"

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.cases[test.id()] = "failed"

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.cases[test.id()] = "failed"


def _tests(suite):
    for t in suite:
        yield from _tests(t) if isinstance(t, unittest.TestSuite) else [t]


def _ids(suite):
    return (t.id() for t in _tests(suite))


def _jobs():
    """Test modules the adapter's whole-suite run runs at once: HERD_REGRESSION_JOBS, else the CPUs, at most 8."""
    try:
        return max(1, int(os.environ["HERD_REGRESSION_JOBS"]))
    except (KeyError, ValueError):
        return min(8, os.cpu_count() or 1)


def _module_run(module, report, env=None):
    """One test module in a process of its own: its {id: outcome}, or None when it did not complete a run."""
    code = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--unittest", module],
                          env=dict(env or os.environ, **{REPORT_ENV: str(report)}), stdin=subprocess.DEVNULL).returncode
    try:
        return json.loads(Path(report).read_text()) if code in (0, 1) else None
    except (OSError, ValueError):
        return None


def _parallel(modules):
    """Run each test module in its own process, `_jobs()` at a time, then each module that had a failure once more,
    alone (one module at a time, its tests in their usual order), and keep that second result: a failure that holds
    in the same order as a serial run decides, one that came only from another process running beside it does not.
    The merged {id: outcome}, or None when a module did not complete a run (an import error, a crash). The processes
    stay in this process's group, so the regression timeout stops them all."""
    with tempfile.TemporaryDirectory(prefix="herd-modules-") as tmp:
        def one(i):
            return _module_run(modules[i], Path(tmp) / f"{i}.json")
        with concurrent.futures.ThreadPoolExecutor(_jobs()) as pool:
            parts = list(pool.map(one, range(len(modules))))
        for i, part in enumerate(parts):
            if isinstance(part, dict) and "failed" in part.values():
                parts[i] = _module_run(modules[i], Path(tmp) / f"{i}-alone.json")
    if any(not isinstance(part, dict) for part in parts):
        return None
    return {k: v for part in parts for k, v in part.items()}


def _file_modules():
    """The module names of the test files discovery reads (test*.py under the tests folder, from the project root)."""
    return {".".join(f.with_suffix("").parts) for f in Path("tests").rglob("test*.py")}


def _package_hooks():
    """Whether a package of the tests folder defines load_tests, which discovery honours and loading one module by
    name does not: such a suite runs serially."""
    return any("load_tests" in f.read_text(errors="replace") for f in Path("tests").rglob("__init__.py"))


def _unittest(names=(), listing=False):
    """The adapter: discover the tests folder and write {id: outcome} to the report; `names` runs only those test ids
    (in this process), and `listing` writes the discovered ids without running them. The whole suite runs one
    module per process, `_jobs()` at a time (`herd done` took 5 to 7 minutes serially on Herd's own suite in the 0.24.8
    smoke), when every test's class lives in a test file discovery read and no package of the tests folder defines
    load_tests; otherwise (a doctest, a FunctionTestCase, a package load_tests) it runs serially, as before.
    ponytail: separate processes do not share state between modules, so a test that only fails after another
    module's test changed a global (a leak) passes here; `[regression] parallel = false` keeps one process."""
    sys.path.insert(0, os.getcwd())
    loader = unittest.defaultTestLoader
    suite = loader.loadTestsFromNames(names) if names else loader.discover("tests", top_level_dir=".")
    if loader.errors:
        return 2
    if listing:
        Path(os.environ[REPORT_ENV]).write_text(json.dumps(sorted(set(_ids(suite)))))
        return 0
    modules = sorted({t.__class__.__module__ for t in _tests(suite)})
    if not names and _jobs() > 1 and len(modules) > 1 and set(modules) <= _file_modules() and not _package_hooks():
        cases = _parallel(modules)
        if cases is None:
            return 2
        Path(os.environ[REPORT_ENV]).write_text(json.dumps(cases))
        return 1 if "failed" in cases.values() else 0
    result = unittest.TextTestRunner(resultclass=_Result).run(suite)
    if loader.errors:
        return 2
    Path(os.environ[REPORT_ENV]).write_text(json.dumps(result.cases))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--unittest"]:
        sys.exit(_unittest(sys.argv[2:]))
    sys.exit(_unittest(listing=True) if sys.argv[1:] == ["--collect"] else 2)
