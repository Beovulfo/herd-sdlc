"""Issue #330: the added-test rule in a repository with a test runner. Shared by tests.test_added_tests, the example
command of the attacks (`python3 tests/added_runner_case.py <scenario.in>`) and tests/refuse_added_tests.py.
A scenario has one item per line:
  repo python|plain          python: a pyproject.toml, so `herd detect` says the test command is pytest
  command <test command>     herd.toml `[test] command`
  toml <line>                a raw herd.toml line
  pytest ok|absent|nomodule  the `pytest` on PATH: a stand-in, none, or one that exits 1 whatever it is given
  add <path> pass|fail|broken|empty|exit3|exit4
The command prints `refused <path>` / `warned <path>`, sorted (`refused herd.toml` for a bad setting), or `ok`.
CI has no pytest, so a stand-in plays it, with pytest's exit codes: 0 pass, 1 fail, 2 cannot load, 5 no tests."""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.added_tests_case import _write, git, herd, named  # noqa: E402

BODIES = {"pass": "def test_x():\n    assert True\n", "fail": "def test_x():\n    assert False\n",
          "broken": "import no_such_module_330\n", "empty": "", "exit3": "# exit 3\n", "exit4": "# exit 4\n"}

STAND_IN = '''#!{python}
import importlib.util, json, os, sys
open(os.environ["STAND_IN_LOG"], "a").write(json.dumps(sys.argv[1:]) + "\\n")
if {nomodule}:
    sys.exit(1)
if sys.argv[-1] == "--version":
    sys.exit(0)
path = sys.argv[-1]
first = open(path).readline()
if first.startswith("# exit "):
    sys.exit(int(first.split()[-1]))
try:
    spec = importlib.util.spec_from_file_location("t", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
except Exception:
    sys.exit(2)
tests = [v for k, v in vars(mod).items() if k.startswith("test_")]
if not tests:
    sys.exit(5)
for t in tests:
    try:
        t()
    except Exception:
        print("1 failed")
        sys.exit(1)
'''

WARNED = re.compile(r"^warning: added test file (\S+) not run")


def run(repo="python", command=None, toml=(), pytest="ok", add=()):
    """(problem lines, warning lines, argument lists the stand-in pytest got)."""
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as bin_:
        os.symlink(shutil.which("git"), os.path.join(bin_, "git"))
        log = Path(bin_) / "log"
        if pytest != "absent":
            exe = Path(bin_) / "pytest"
            exe.write_text(STAND_IN.format(python=sys.executable, nomodule=pytest == "nomodule"))
            exe.chmod(0o755)
        git(tmp, "init", "-q")
        if repo == "python":
            _write(tmp, "pyproject.toml", '[project]\nname = "x"\n')
        lines = (["[test]", f"command = {json.dumps(command)}"] if command is not None else []) + list(toml)
        if lines:
            _write(tmp, "herd.toml", "\n".join(lines) + "\n")
        git(tmp, "add", "-A")
        git(tmp, "commit", "-q", "--allow-empty", "-m", "base")
        head = git(tmp, "rev-parse", "HEAD").strip()
        for path, kind in add:
            _write(tmp, path, BODIES.get(kind, kind))
        old = {k: os.environ.get(k) for k in ("PATH", "STAND_IN_LOG")}
        os.environ.update(PATH=bin_, STAND_IN_LOG=str(log))  # only git and the stand-in: never a real pytest
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                probs = herd.added_tests_failing(tmp, {"head": head})
        finally:
            for k, v in old.items():
                os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)
        calls = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        return probs, [x for x in err.getvalue().splitlines() if x.startswith("warning:")], calls


def warned(lines):
    return [m.group(1) for m in (WARNED.match(x) for x in lines) if m]


def scenario(path):
    """The sorted result lines of a scenario file (see the module doc)."""
    kw = {"repo": "plain", "toml": [], "add": []}
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        key, _, rest = line.strip().partition(" ")
        if key == "add":
            kw["add"].append(tuple(rest.split()))
        elif key == "toml":
            kw["toml"].append(rest)
        else:
            kw[key] = rest
    probs, warns, _ = run(**kw)
    out = [f"refused {f}" for f in named(probs)] + [f"warned {f}" for f in warned(warns)]
    out += ["refused herd.toml"] if any(x.startswith("herd.toml:") for x in probs) else []
    return sorted(out) or ["ok"]


if __name__ == "__main__":
    print("\n".join(scenario(sys.argv[1])))
