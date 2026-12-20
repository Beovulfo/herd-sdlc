"""Baseline-aware regression checks. Reports are read from a fresh file, never from stdout."""
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import herd_detect

DEFAULT_TIMEOUT = 300
INIT_BUDGET = 60  # s: `herd init` waits this long for the baseline; a slower suite finishes it in the background
REPORT_ENV = "HERD_REGRESSION_REPORT"


def plan(root):  # noqa: C901
    root = Path(root)
    config = root / "herd.toml"
    project = tomllib.loads(config.read_text()) if config.exists() else {}
    cfg = project.get("regression", {})
    if not isinstance(cfg, dict) or set(cfg) - {"command", "timeout_s", "enabled"}:
        raise ValueError("herd.toml: [regression] accepts command, timeout_s and enabled")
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
        return {"command": python["test"] + ' --junitxml="$HERD_REGRESSION_REPORT"',
                "timeout_s": timeout, "format": "junit"}
    if (tests / "__init__.py").is_file() and files:
        return {"command": shlex.join([sys.executable, str(Path(__file__).resolve()), "--unittest"]),
                "timeout_s": timeout, "format": "json"}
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
        for attr, count in (("tests", len(cases)),
                            ("failures", sum(c.find("failure") is not None for c in cases)),
                            ("errors", sum(c.find("error") is not None for c in cases)),
                            ("skipped", sum(c.find("skipped") is not None for c in cases))):
            if attr in suite.attrib and int(suite.attrib[attr]) != count:
                raise ValueError(f"incomplete JUnit report ({attr} count)")
    return results


def _read_report(path, fmt):
    results = _junit(path) if fmt == "junit" else json.loads(path.read_text())
    if not isinstance(results, dict) or not results or any(
            not isinstance(k, str) or not k or v not in ("passed", "failed", "skipped")
            for k, v in results.items()):
        raise ValueError("no complete per-test results")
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


def run(root, spec, timeout=None):  # noqa: C901
    """Run the frozen command, bound the whole process group, and reject incomplete reports."""
    if spec.get("status") == "not-checked":
        return spec
    budget = min(spec["timeout_s"], timeout) if timeout is not None else spec["timeout_s"]
    with tempfile.TemporaryDirectory(prefix="herd-regression-") as tmp:
        report = Path(tmp) / "report"
        env = dict(os.environ, **{REPORT_ENV: str(report), "PYTHONDONTWRITEBYTECODE": "1"})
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
            if code not in (0, 1):
                raise ValueError(f"suite exited {code} (not a completed test run)")
            results = _read_report(report, spec["format"])
            if (code == 0) != ("failed" not in results.values()):
                raise ValueError("suite exit code disagrees with report")
        except (OSError, ValueError, ET.ParseError) as e:
            return {"status": "unavailable", "reason": f"suite report unavailable: {e}"}
        return {"status": "recorded", "tests": results}


def baseline(root, timeout=None):
    spec = plan(root)
    return spec if spec.get("status") == "not-checked" else {"spec": spec, **run(root, spec, timeout)}


def over_budget(record, budget):
    """True when only the init budget stopped the baseline: the suite's own timeout_s is longer, so it may finish."""
    return (record.get("status") == "unavailable" and record.get("timed_out") == budget
            and record["spec"]["timeout_s"] > budget)


def snapshot(root, head):
    """The commit a background baseline runs on: the start commit with the tracked changes present at init
    (`git stash create`, which touches neither the working tree nor the stash list), or the start commit itself.
    ponytail: untracked files present at init are not in it."""
    p = subprocess.run(["git", "stash", "create"], cwd=root, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else head


_STARTED = []  # kept, so no ResourceWarning is printed for a process that outlives this command


def start_background(root, out, record, commit):
    """Finish the baseline in a detached process (`herd init` returns at once): the frozen command run in a temporary
    worktree of `commit`, the result written to `out` (guarded Herd state), which `herd done` waits for."""
    Path(out).write_text(json.dumps({"status": "running", "commit": commit}) + "\n")
    _STARTED.append(subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--background", str(root), str(out), commit,
                      json.dumps(record["spec"])], cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=os.name == "posix"))


def _write(out, record):
    tmp = Path(str(out) + ".tmp")
    tmp.write_text(json.dumps(record) + "\n")
    os.replace(tmp, out)  # a reader never sees half a file


def _background(root, out, commit, spec):
    _write(out, {"status": "running", "commit": commit, "pid": os.getpid()})
    try:
        new = rebuild(root, {"spec": spec}, commit, when="in the background after herd init")
    except Exception as e:  # noqa: BLE001 - any failure is a record herd done reads, never a silent pass
        new = {"status": "unavailable", "reason": f"background baseline failed: {e!r}"[:300]}
    _write(out, new or {"status": "unavailable", "reason": "background baseline: git could not add a worktree"})
    return 0


def alive(pid):
    """False only when the process is known to be gone (POSIX); elsewhere it counts as running."""
    if os.name != "posix" or not isinstance(pid, int):
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def rebuild(root, record, head, timeout=None, when="at herd done"):
    """The baseline again, when the one taken at init is unavailable (a timeout on a loaded machine, say): the frozen
    command run in a temporary worktree of the task's start commit, so it never comes from modified code. The
    record, marked rebuilt, or None when it cannot be tried (no spec or start commit, git cannot add the worktree).
    ponytail: uncommitted changes present at init are not in the start commit (a background baseline passes the
    `snapshot` commit, which has them)."""
    spec = (record or {}).get("spec")
    if not spec or not head:
        return None
    prefix = subprocess.run(["git", "rev-parse", "--show-prefix"], cwd=root, capture_output=True, text=True)
    with tempfile.TemporaryDirectory(prefix="herd-baseline-") as tmp:
        wt = Path(tmp) / "start"
        add = subprocess.run(["git", "worktree", "add", "--detach", "-q", str(wt), head], cwd=root,
                             capture_output=True, text=True)
        if add.returncode or prefix.returncode:
            return None
        try:
            result = run(wt / prefix.stdout.strip(), spec, timeout)
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=root, capture_output=True)
    return {"spec": spec, **result, "rebuilt": f"{when}, from start commit {head[:12]}"}


def describe(record):
    if not record:
        return "not checked (task predates regression baselines)"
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
    failures = [f"existing test regressed: {name} ({current['tests'].get(name, 'missing')})"
                for name, old in sorted(record["tests"].items())
                if old == "passed" and current["tests"].get(name) != "passed"]
    failures += [f"test newly failing: {name} ({'skipped at init' if name in record['tests'] else 'not in the baseline'})"
                 for name, now in sorted(current["tests"].items())
                 if now == "failed" and record["tests"].get(name) in (None, "skipped")]
    return failures, current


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


def _unittest():
    sys.path.insert(0, os.getcwd())
    suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
    result = unittest.TextTestRunner(resultclass=_Result).run(suite)
    if unittest.defaultTestLoader.errors:
        return 2
    Path(os.environ[REPORT_ENV]).write_text(json.dumps(result.cases))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--background"] and len(sys.argv) == 6:
        sys.exit(_background(sys.argv[2], sys.argv[3], sys.argv[4], json.loads(sys.argv[5])))
    sys.exit(_unittest() if sys.argv[1:] == ["--unittest"] else 2)
