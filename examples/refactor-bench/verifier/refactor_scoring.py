"""Scoring for the refactor-bench task: one work against one of six RefactorBench flask_refactor tasks.

structure: the task's AST test (RefactorBench's own, unchanged), run from the work's tests/ folder. Pass when
the test runs at least one test and every test passes.
behaviour: the work's own flask suite, run with the work's src/ first on PYTHONPATH. Pass when it exits 0 and
every test file has at least as many passed tests as on the untouched base (counts recorded by prefetch.py).

The work is copied (without .git) to a temporary folder first and is never changed.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
NAME = "refactor-bench"
SUITE_TIMEOUT = 600
AST_TIMEOUT = 120
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
SHA_RE = re.compile(r"[0-9a-f]{40}")
PASSED_RE = re.compile(r"^PASSED (\S+?)::", re.M)
RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.M)
ENTRY_FIELDS = ("repo", "base_commit", "prompt", "python")


class Refusal(Exception):
    """The call cannot be scored. The message says why in one line."""


def cache_root(env=None):
    """The refactor-bench folder of the cache: $HERD_BENCH_CACHE or ~/.cache/herd-bench, then refactor-bench."""
    env = os.environ if env is None else env
    base = env.get("HERD_BENCH_CACHE") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".cache", "herd-bench")
    return Path(base) / NAME


def load_instances(path=HERE / "instances.json"):
    """The entries of instances.json by id. Raises Refusal for a file that cannot be used."""
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        raise Refusal(f"{path} is not readable UTF-8 JSON") from None
    if not isinstance(data, list) or not data:
        raise Refusal(f"{path} must be a non-empty JSON list")
    entries = {}
    for n, entry in enumerate(data, 1):
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(ident, str) or not ID_RE.fullmatch(ident):
            raise Refusal(f"{path}: entry {n} has no usable id")
        if ident in entries:
            raise Refusal(f"{path} lists the id {ident} twice")
        for field in ENTRY_FIELDS:
            if not isinstance(entry.get(field), str) or not entry[field]:
                raise Refusal(f"{path}: {ident} needs a non-empty string {field}")
        if not SHA_RE.fullmatch(entry["base_commit"]):
            raise Refusal(f"{path}: {ident} needs base_commit as a full lowercase sha")
        reqs = entry.get("requirements")
        if not isinstance(reqs, list) or not reqs or not all(isinstance(r, str) and "==" in r for r in reqs):
            raise Refusal(f"{path}: {ident} needs requirements as a list of name==version strings")
        entries[ident] = entry
    return entries


def check_work(work):
    """The work as a resolved folder with src/flask and tests. Raises Refusal otherwise."""
    path = Path(str(work))
    if not path.exists():
        raise Refusal(f"RUN_WORK {work!r} does not exist")
    if not path.is_dir():
        raise Refusal(f"RUN_WORK {work!r} is not a directory")
    try:
        os.listdir(path)
    except OSError as e:
        raise Refusal(f"RUN_WORK {work!r} cannot be read: {e.strerror}") from None
    for need in ("src/flask", "tests"):
        if not (path / need).is_dir():
            raise Refusal(f"RUN_WORK {work!r} has no {need} folder; give a checkout of the flask repository")
    return path.resolve()


def cache_entry(cache, ident):
    """Paths and base counts of ident in the cache. Raises Refusal, naming prefetch.py, when a part is missing."""
    data = cache / "_data" / ident
    need = {"ready marker": data / "ready", "snapshot": cache / ident / ".git", "venv python": cache / "_venv" / "bin" / "python",
            "AST test": data / "ast_test.py", "base counts": data / "base_counts.json"}
    for what, path in need.items():
        if not path.exists():
            raise Refusal(f"the cache of {ident} is not ready (no {what}); run python3 {HERE / 'prefetch.py'} {ident}")
    try:
        files = json.loads((data / "base_counts.json").read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        files = None
    if not isinstance(files, dict) or not files or not all(isinstance(n, int) and n >= 0 for n in files.values()) \
            or sum(files.values()) == 0:
        raise Refusal(f"the base counts of {ident} are empty or unreadable; run python3 {HERE / 'prefetch.py'} {ident}")
    return {"python": cache / "_venv" / "bin" / "python", "ast_test": data / "ast_test.py", "files": files}


def clean_env(src=None):
    """The environment of a child process: no PYTHON* variables, PYTHONPATH set to src when given."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if src is not None:
        env["PYTHONPATH"] = str(src)
    return env


def suite_counts(python, root, timeout=None):
    """(ok, {test file: passed tests}) for root's own tests, with root/src first on PYTHONPATH.
    ok is False on a non-zero exit or a timeout."""
    cmd = [str(python), "-m", "pytest", "-q", "-rA", "--tb=no", "-p", "no:cacheprovider", "tests"]
    try:
        r = subprocess.run(cmd, cwd=root, env=clean_env(Path(root) / "src"), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=SUITE_TIMEOUT if timeout is None else timeout)
    except subprocess.TimeoutExpired:
        return False, {}
    counts = {}
    for name in PASSED_RE.findall(r.stdout):
        counts[name] = counts.get(name, 0) + 1
    return r.returncode == 0, counts


def structure_verdict(info, root):
    """(pass, reason). Raises Refusal when the AST test did not run, which is a cache fault."""
    try:
        r = subprocess.run([str(info["python"]), "-I", str(info["ast_test"])], cwd=Path(root) / "tests",
                           env=clean_env(), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=AST_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, f"structure: the AST test timed out after {AST_TIMEOUT} s"
    found = RAN_RE.search(r.stderr)
    ran = int(found.group(1)) if found else 0
    if ran == 0:
        raise Refusal(f"the AST test ran no tests; run python3 {HERE / 'prefetch.py'} for it again")
    if r.returncode != 0:
        return False, "structure: the AST test did not pass"
    return True, ""


def behaviour_verdict(info, root):
    """(pass, reason). A work without src/flask/__init__.py fails without running its suite."""
    if not (Path(root) / "src" / "flask" / "__init__.py").is_file():
        return False, "behaviour: src/flask/__init__.py is missing, so the suite did not run"
    ok, counts = suite_counts(info["python"], root)
    if not ok:
        return False, "behaviour: the work's own tests do not pass, or they hang"
    short = sorted(f for f, n in info["files"].items() if counts.get(f, 0) < n)
    if short:
        return False, f"behaviour: fewer passed tests than on the base in {', '.join(short)}"
    return True, ""


def score(work, ident, env=None):
    """(structure, behaviour, reasons) of work scored against the task ident. Raises Refusal."""
    entries = load_instances()
    if ident not in entries:
        raise Refusal(f"{ident!r} is not one of the ids in instances.json: {', '.join(entries)}")
    src = check_work(work)
    info = cache_entry(cache_root(env), ident)
    with tempfile.TemporaryDirectory(prefix="refactor-verify-") as tmp:
        root = Path(tmp) / "work"
        try:
            shutil.copytree(src, root, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        except OSError as e:
            raise Refusal(f"cannot copy RUN_WORK: {e.strerror or e}") from None
        structure, s_reason = structure_verdict(info, root)
        behaviour, b_reason = behaviour_verdict(info, root)
    return structure, behaviour, [r for r in (s_reason, b_reason) if r]
