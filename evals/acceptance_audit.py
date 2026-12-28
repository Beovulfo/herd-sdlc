"""Bounded evidence for offline analysis of accepted benchmark misses."""
import difflib
import json
import os
import re
from pathlib import Path

from evals.runs import _read
from plugin.scripts import herd_review

SKIP = {".git", ".herd", ".pytest_cache", "__pycache__", ".venv", "node_modules"}
SECRET = re.compile(r"(?i)(?:sk-ant-|gh[pousr]_|github_pat_|bearer |private key|password\s*=|token\s*=).*")


def sources(work):
    """Snapshot regular Python source from the fixture, including untracked tests."""
    files = {}
    if work.is_symlink():
        return files
    for folder, dirs, names in os.walk(work):
        dirs[:] = sorted(set(dirs) - SKIP)
        for name in sorted(names):
            p = Path(folder, name)
            if p.suffix != ".py" or p.is_symlink() or not p.is_file():
                continue
            try:
                if p.stat().st_size <= 1024 * 1024:
                    files[p.relative_to(work).as_posix()] = p.read_bytes()
            except OSError:
                continue
    return files


def delta(before, after):
    changes = []
    remaining = 65536
    for name in sorted(before.keys() | after.keys()):
        if before.get(name) == after.get(name):
            continue
        a, b = [d.get(name, b"").decode(errors="replace").splitlines(True) for d in (before, after)]
        diff = "".join(difflib.unified_diff(a, b, "a/" + name, "b/" + name, n=2))
        diff = SECRET.sub("[redacted]", diff)
        changes.append(dict(file=name, patch=diff[:remaining], truncated=len(diff) > remaining))
        remaining = max(0, remaining - len(diff))
    return changes


def review_calls(run):
    return sum(c["name"] in ("Agent", "Task") and not c["is_error"]
               and c["input"].get("subagent_type") in ("herd:herd-reviewer", "herd-reviewer") for c in run.tool_calls())


def reviews(run, routes):
    """Report only eligible tasks. Never copy session paths or raw reviewer messages into metrics."""
    if not routes:
        return {}
    out = {}
    for slug, entry in run.herd_tasks().items():
        if routes.get(slug, {}).get("route") not in ("fix", "standard"):
            continue
        path = run.work / ".herd/tasks" / slug / "review.json"
        try:
            record = json.loads(_read(path)) if os.path.lexists(path) else None
            state = herd_review.status(record, entry["task"])
            out[slug] = {"status": state}
            if state == "completed":
                out[slug]["findings"] = [g["criterion"] for g in record["verdict"]["findings"]]
        except (OSError, ValueError, RecursionError):
            out[slug] = {"status": "invalid"}
    return out


def _items(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, list) else []


def _summary(folder, task, failing):
    try:
        record = json.loads(_read(folder / "regression.json"))
    except (ValueError, OSError):
        record = {}
    record = record if isinstance(record, dict) else {}
    tests = record.get("tests") or {}
    tests = tests if isinstance(tests, dict) else {}
    criteria = _items(task["task"], "criteria")
    results = _items(task["evidence"], "results")
    return {"criteria": [{k: SECRET.sub("[redacted]", str(c[k])[:1024])
                          for k in ("id", "source", "text", "check") if k in c}
                         for c in criteria[:30] if isinstance(c, dict)],
            "results": [{k: r.get(k) for k in ("id", "status", "zero_tests")}
                        for r in results[:30] if isinstance(r, dict)],
            "regression": record.get("status"), "suite_size": len(tests),
            "reused": bool(record.get("reused_from")),
            "local_outcomes": {t: tests.get(t.split("::", 1)[-1] if t.startswith(".::") else t, "absent")
                               for t in failing}}


def capture(run, before, failing):
    tasks = {slug: _summary(run.work / ".herd/tasks" / slug, task, failing)
             for slug, task in run.herd_tasks().items() if task["done"]}
    return {"tasks": tasks, "python_changes": delta(before, sources(run.work))}
