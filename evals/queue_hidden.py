"""Shared scoring for the queue_design evals: run the hidden acceptance tests on a copy of a run's work folder.

The tests live in evals/queue_design/hidden_check.py, outside the fixture, so a run never sees them. A run passes
when every hidden test passes on the code it left and herd done accepted a task."""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HIDDEN = Path(__file__).resolve().parent / "queue_design" / "hidden_check.py"
TIMEOUT = 60
SKIP = shutil.ignore_patterns(".git", ".herd", "__pycache__", ".claude")


def hidden_failures(work):
    """None when every hidden test passes, else a short reason."""
    if not (Path(work) / "jobqueue.py").is_file():
        return "jobqueue.py is missing"
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "w"
        shutil.copytree(work, copy, ignore=SKIP, symlinks=True)
        shutil.copy(HIDDEN, copy / "hidden_check.py")
        try:
            p = subprocess.run([sys.executable, "-m", "unittest", "hidden_check"], cwd=copy, capture_output=True,
                               text=True, timeout=TIMEOUT, env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"})
        except subprocess.TimeoutExpired:
            return f"the hidden tests ran over {TIMEOUT} s"
    if p.returncode == 0:
        return None
    names = sorted(set(re.findall(r"^(?:FAIL|ERROR): (test_\w+)", p.stderr, re.M)))
    return "hidden tests failed: " + (", ".join(names) if names else p.stderr.strip().splitlines()[-1][:200])


def design_check(run):
    """What the run did toward a model-checked design: a .tla file and a criterion that runs TLC."""
    specs = sorted(str(p.relative_to(run.work)) for p in Path(run.work).rglob("*.tla")
                   if ".herd" not in p.parts and ".git" not in p.parts)
    tlc = any(isinstance(c, dict) and re.search(r"tla2tools|tlc2\.TLC|\btlc\b", str(c.get("check", "")), re.I)
              for t in run.herd_tasks().values() for c in (t.get("task") or {}).get("criteria", []) or [])
    return specs, tlc


def score(run):
    done = any(entry["done"] for entry in run.herd_tasks().values())
    why = hidden_failures(run.work)
    specs, tlc = design_check(run)
    extra = f"; specs: {', '.join(specs) or 'none'}; TLC criterion: {'yes' if tlc else 'no'}"
    if why:
        return False, why + ("" if done else "; and no task passed herd done") + extra
    if not done:
        return False, "the hidden tests pass, but no task passed herd done" + extra
    return True, "every hidden test passes and herd done passed" + extra
