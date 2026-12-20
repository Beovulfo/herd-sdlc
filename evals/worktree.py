"""What a run changed in its work folder: the working tree (committed or not) against the run's baseline commit, the
root commit that run_leg made. Read with git; .herd and caches are left out. Used by scorers that judge the diff."""
import subprocess
from pathlib import PurePosixPath

IGNORED_PARTS = {".herd", "__pycache__", ".pytest_cache", ".ruff_cache"}
CODE_SUFFIXES = frozenset({".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt", ".rb",
                           ".php", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".swift", ".sh"})


def _git(work, *args):
    r = subprocess.run(["git", "-C", str(work), *args], capture_output=True, text=True,
                       env={"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/bin:/bin"})
    return r.stdout if r.returncode == 0 else None


def is_test(path):
    p = PurePosixPath(path)
    return (p.name.startswith("test_") or p.name.startswith("check_") or p.stem.endswith("_test")
            or bool({"test", "tests"} & set(p.parts)))


def is_code(path):
    return PurePosixPath(path).suffix in CODE_SUFFIXES and not is_test(path)


def changes(work):
    """{path: lines added plus removed} of every file that differs from the baseline commit, untracked files counted
    in full; None when the folder is no git repository with a root commit."""
    roots = _git(work, "rev-list", "--max-parents=0", "HEAD")
    if not roots:
        return None
    base = roots.split()[-1]
    out = {}
    numstat = _git(work, "diff", "--numstat", "--no-renames", base, "--")
    for line in (numstat or "").splitlines():
        added, removed, path = line.split("\t", 2)
        out[path] = (int(added) if added.isdigit() else 1) + (int(removed) if removed.isdigit() else 1)
    for path in (_git(work, "ls-files", "--others", "--exclude-standard") or "").splitlines():
        try:
            with open(f"{work}/{path}", encoding="utf-8", errors="replace") as fh:
                out[path] = sum(1 for _ in fh)
        except OSError:
            out[path] = 1
    return {p: n for p, n in out.items() if not IGNORED_PARTS & set(PurePosixPath(p).parts)}
