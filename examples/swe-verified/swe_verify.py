#!/usr/bin/env python3
"""Score the work of a run on one swe-verified instance.

  python3 swe_verify.py RUN_WORK ID

RUN_WORK is a folder that holds the instance's package folder (instances.json, "package"). Its working tree is
scored, committed or not; its .git is not copied and RUN_WORK is never changed. The cache must hold the instance
(prefetch.py ID). The test files the test patch names are restored from the base commit first, then the test patch
is applied, so a run cannot pass by editing its own tests. The tests run on the host, without a container.
Rows whose FAIL_TO_PASS names bare test functions (sympy) run the test files of the test patch, and a bare name
passes when every node id of that function passes; PASS_TO_PASS then keeps the entries that are plain names.

Stdout is exactly one line, "ID resolved=yes|no FAIL_TO_PASS p/n PASS_TO_PASS p/n", exit 0 for either answer;
resolved=yes needs both counts full. Failing ids go to stderr. A refused call prints one line on stderr and exits 2.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from prefetch import READY, cache_root, load_instances, one_line

HERE = Path(__file__).resolve().parent
TIMEOUT_S = 600
PASSING = ("passed", "xfailed")
DIFF_RE = re.compile(r"^diff --git a/(.+) b/(.+)$", re.M)


def parse_ids(value, name):
    """A row id list as a list of strings: a JSON list, or the JSON text of one. Raises ValueError."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError(f"{name} is neither a list nor JSON text of one") from None
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ValueError(f"{name} is not a list of strings")
    return value


def row_lists(row, entry):
    """(FAIL_TO_PASS, PASS_TO_PASS) of the cached row, checked against instances.json. Raises ValueError."""
    if not isinstance(row, dict):
        raise ValueError("the cached row is not a JSON object")
    if row.get("instance_id") != entry["id"] or row.get("base_commit") != entry["base_commit"]:
        raise ValueError("the cached row's instance_id or base_commit differs from instances.json")
    fail = parse_ids(row.get("FAIL_TO_PASS"), "FAIL_TO_PASS")
    pass_ = parse_ids(row.get("PASS_TO_PASS"), "PASS_TO_PASS")
    if not fail:
        raise ValueError("FAIL_TO_PASS is empty")
    if set(fail) & set(pass_):
        raise ValueError("an id is in both FAIL_TO_PASS and PASS_TO_PASS")
    return fail, pass_


def load_cached_row(data_dir, entry):
    try:
        row = json.loads((data_dir / "swe_row.json").read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        raise ValueError("the cached row cannot be read") from None
    return row_lists(row, entry)


def patch_paths(patch_bytes):
    """The files a test patch names in its diff --git lines. Raises ValueError for a renamed or empty patch."""
    paths = set()
    for old, new in DIFF_RE.findall(patch_bytes.decode("utf-8", "replace")):
        if old != new:
            raise ValueError("the test patch renames a file")
        paths.add(old)
    if not paths:
        raise ValueError("the test patch names no file")
    return sorted(paths)


def inside(path, root):
    real = os.path.realpath(path)
    return real == root or real.startswith(root + os.sep)


def copy_work(run_work, dest):
    """A copy of RUN_WORK without its top-level .git, made a git repository so git apply works."""
    top = os.path.realpath(run_work)

    def ignore(folder, names):
        return {".git"} if os.path.realpath(folder) == top else set()

    shutil.copytree(run_work, dest, symlinks=True, ignore=ignore)
    if subprocess.run(["git", "init", "-q", str(dest)], capture_output=True).returncode:
        raise ValueError("cannot make the copy a git repository")


def restore_tests(copy, gitdir, base, paths):
    """Each file of the test patch goes back to its bytes at base, or is deleted when it is new at base."""
    root = os.path.realpath(copy)
    for rel in paths:
        target = os.path.join(copy, rel)
        if not inside(os.path.dirname(target), root):
            raise ValueError(f"the test patch path {rel} leaves the copy")
        if os.path.islink(target) or os.path.isfile(target):
            os.remove(target)
        elif os.path.isdir(target):
            shutil.rmtree(target)
        shown = subprocess.run(["git", f"--git-dir={gitdir}", "show", f"{base}:{rel}"], capture_output=True)
        if shown.returncode == 0:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            Path(target).write_bytes(shown.stdout)


def apply_patch(copy, patch):
    if subprocess.run(["git", "-C", str(copy), "apply", str(patch)], capture_output=True).returncode:
        raise ValueError("the test patch does not apply to the base commit")


VERSION_TUPLE = 'version_tuple = tuple(int(p) if p.isdigit() else p for p in version.split("."))\n'


def write_version(copy, entry):
    """Pytest's version file, which setuptools_scm would write in a git checkout (pytest 7 also imports
    version_tuple)."""
    if "version" in entry:
        text = f'version = "{entry["version"]}"\n__version__ = version\n' + VERSION_TUPLE
        target = Path(copy, entry["package"], "_version.py")
        target.unlink(missing_ok=True)
        target.write_text(text, encoding="utf-8")


def read_report(path):
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def run_tests(python, copy, source, files, tmp):
    """The pytest outcome of each node id, or {} when no report is written or the run is over TIMEOUT_S."""
    plugin, home, tdir = tmp / "plugin", tmp / "home", tmp / "t"
    for folder in (plugin, home, tdir):
        folder.mkdir()
    shutil.copy(HERE / "verifier" / "swe_report.py", plugin / "swe_report.py")
    report = tmp / "report.json"
    env = {"PATH": f"{os.path.dirname(python)}:/usr/bin:/bin", "HOME": str(home), "TMPDIR": str(tdir),
           "LANG": "en_US.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "SWE_REPORT": str(report),
           "PYTHONPATH": os.pathsep.join([os.path.join(copy, source), str(plugin)])}
    timed_out = False
    with open(tmp / "pytest.log", "wb") as log:
        proc = subprocess.Popen([python, "-m", "pytest", "-p", "swe_report", *files], cwd=copy, env=env,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            proc.wait(timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            timed_out = True
    if proc.returncode == 4:
        for line in (tmp / "pytest.log").read_text(errors="replace").splitlines()[:90]:
            if re.search(r'Error|ERROR|Exception|\.py:[0-9]|unknown|usage:|not found|configfile|ImportError',line):
                print("STARTUP", re.sub(r'[a-zA-Z0-9_-]{32,}', '[long]', line[:300]), flush=True)
    results = {} if timed_out else read_report(report)
    if os.environ.get("HERD_SWE_DIAGNOSTICS") == "1":
        counts = None
        try:
            counts = json.loads((tmp / "report.json.counts").read_text())
        except (OSError, ValueError):
            pass
        emit_diagnostics(proc.returncode, timed_out, results, counts)
    return results


def emit_diagnostics(exit_code, timed_out, results, counts):
    """Emit only numeric metadata and fixed labels. Missing results are not assertion failures."""
    if not (isinstance(counts, list) and len(counts) == 2 and all(type(n) is int and n >= 0 for n in counts)):
        counts = [None, None]
    collected, errors = counts
    if timed_out:
        status = "timeout"
    elif errors:
        status = "collection_error"
    elif exit_code == 5 or collected == 0:
        status = "no_tests"
    elif exit_code not in (0, 1):
        status = "pytest_error"
    elif not results:
        status = "missing_or_empty_report"
    elif collected is None or len(results) != collected:
        status = "partial_report"
    else:
        status = "reported"
    print("SWE_DIAG " + json.dumps(dict(status=status, exit=exit_code, collected=collected,
                                         collection_errors=errors, reported=len(results),
                                         failed=sum(v == "failed" for v in results.values()))), file=sys.stderr)


def passed(outcomes, test_id):
    """True when test_id passes: its exact outcome, for a cut id ('[' without ']') every id it starts, and for a bare
    function name (sympy rows) every node id whose last part is that function, parametrized or not."""
    if "::" not in test_id:
        found = [v for k, v in outcomes.items() if k.rsplit("::", 1)[-1].split("[", 1)[0] == test_id]
    elif test_id in outcomes:
        found = [outcomes[test_id]]
    elif "[" in test_id and not test_id.endswith("]"):
        found = [v for k, v in outcomes.items() if k.startswith(test_id)]
    else:
        found = []
    return bool(found) and all(v in PASSING for v in found)


def count(ids, outcomes):
    """(passed, total, failing ids) for ids."""
    bad = [i for i in ids if not passed(outcomes, i)]
    return len(ids) - len(bad), len(ids), bad


def score(run_work, entry, root, fail, pass_, runner):
    """(the one-line answer, failing ids) for RUN_WORK. The caller has checked the cache and the lists."""
    inst = entry["id"]
    gitdir = root / inst / ".git"
    if not gitdir.is_dir():
        raise ValueError(f"the snapshot of {inst} is missing; run prefetch.py {inst}")
    paths = patch_paths((root / "_data" / inst / "swe_test.patch").read_bytes())
    bare = not any("::" in x for x in fail)
    valid_pass = [x for x in pass_ if (x.isidentifier() if bare else "::" in x)]
    with tempfile.TemporaryDirectory(prefix="swe-verify-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        copy = tmp / "copy"
        copy_work(run_work, copy)
        restore_tests(copy, gitdir, entry["base_commit"], paths)
        apply_patch(copy, root / "_data" / inst / "swe_test.patch")
        write_version(copy, entry)
        if bare:
            named = [p for p in paths if os.path.basename(p).startswith("test_") and p.endswith(".py")]
        else:
            named = [x.split("::")[0] for x in fail + valid_pass if "::" in x]
        files = sorted({f for f in named if os.path.isfile(os.path.join(copy, f))})
        if not files and os.environ.get("HERD_SWE_DIAGNOSTICS") == "1":
            print('SWE_DIAG {"status":"no_files"}', file=sys.stderr)
        outcomes = runner(str(root / "_venv" / inst / "bin" / "python"), copy, entry["source"], files, tmp) \
            if files else {}
        f_p, f_n, f_bad = count(fail, outcomes)
        p_p, p_n, p_bad = count(valid_pass, outcomes)
    resolved = "yes" if f_p == f_n and p_p == p_n else "no"
    line = f"{inst} resolved={resolved} FAIL_TO_PASS {f_p}/{f_n} PASS_TO_PASS {p_p}/{p_n}"
    return line, f_bad + p_bad


def check_run_work(run_work, package):
    if not os.path.isdir(run_work):
        raise ValueError(f"RUN_WORK {run_work} is not a folder")
    if not os.path.isdir(os.path.join(run_work, package)):
        raise ValueError(f"RUN_WORK has no {package} folder")


def main(argv, env=None, runner=run_tests):
    """0 for a scored answer, 2 for a refusal (one line on stderr)."""
    try:
        if len(argv) != 2:
            raise ValueError("usage: swe_verify.py RUN_WORK ID")
        run_work, inst = argv
        entry = load_instances().get(inst)
        if entry is None:
            raise ValueError(f"{inst!r} is not an id in instances.json")
        root = cache_root(env)
        data_dir = root / "_data" / inst
        if not (data_dir / READY).exists():
            raise ValueError(f"{inst} is not prefetched; run prefetch.py {inst}")
        fail, pass_ = load_cached_row(data_dir, entry)
        check_run_work(run_work, entry["package"])
        if not (root / "_venv" / inst / "bin" / "python").exists():
            raise ValueError(f"the venv of {inst} is missing; run prefetch.py {inst}")
        line, failing = score(run_work, entry, root, fail, pass_, runner)
    except (OSError, ValueError) as err:
        print(f"swe_verify: refused: {one_line(err)}", file=sys.stderr)
        return 2
    print(line)
    for test_id in failing:
        print(f"FAIL {test_id}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
