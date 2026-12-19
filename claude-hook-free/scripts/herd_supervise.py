"""herd supervise (issue #382): run a coding agent, wait for it, then decide from Herd's own state whether its task
is done. The verdict is never read from evidence.md, .herd/active, the agent's output or its exit code: it is
done_problems(), the rule `herd done` itself refuses with, recomputed after the agent exits.

Standard library only. Python 3.11+."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

EXIT = {"complete": 0, "incomplete": 1, "cancelled": 3}


def _tasks(h, root):
    """{(task root, slug): a fingerprint of its folder} for the tasks here and in their own worktrees."""
    out = {}
    for base in [Path(root)] + [Path(p) for p in h.elsewhere(root).values()]:
        tasks = base / ".herd" / "tasks"
        for d in sorted(tasks.iterdir()) if tasks.is_dir() else []:
            if d.is_dir():
                out[(str(base), d.name)] = tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size)
                                                 for f in sorted(d.iterdir()) if f.is_file())
    return out


def _kill(proc, sig):
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, sig)  # the agent leads its own group: this reaches its children too
        else:  # ponytail: Windows has no process groups here; only the agent itself is stopped
            proc.kill() if sig != signal.SIGTERM else proc.terminate()
    except (ProcessLookupError, PermissionError):
        pass


def _wait(proc, stop, grace):
    """Wait for the agent; once the supervisor is stopped, SIGKILL the group after `grace` seconds."""
    deadline = None
    while proc.poll() is None:
        if stop and deadline is None:
            deadline = time.monotonic() + grace
        if deadline is not None and time.monotonic() > deadline:
            _kill(proc, signal.SIGKILL)
            proc.wait()
            break
        time.sleep(0.05)
    if stop:
        _kill(proc, signal.SIGKILL)  # what is left of the group after the agent itself ended


def _pick(before, after, task):
    """(the task keys found, the problem when there is not exactly one)."""
    if task:
        found = [k for k in after if k[1] == task]
        return found, "" if found else f"no Herd task `{task}` here or in this checkout's worktrees"
    found = [k for k, v in after.items() if before.get(k) != v]
    if not found:
        return found, "no Herd task was started or changed during the run"
    if len(found) > 1:
        return found, ("several Herd tasks changed during the run (" + ", ".join(k[1] for k in found)
                       + "): pass --task SLUG")
    return found, ""


def run(h, root, argv, task=None, grace=10.0, stdio=None):
    """Run argv in its own process group and return the report (a dict). OSError when argv cannot start."""
    before, began = _tasks(h, root), time.time()
    proc = subprocess.Popen(argv, cwd=root, stdin=subprocess.DEVNULL, stdout=stdio, stderr=stdio,
                            start_new_session=True)
    stop = []

    def on_signal(signum, _frame):
        if not stop:
            stop.append(signum)
            _kill(proc, signal.SIGTERM)

    old = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        _wait(proc, stop, grace)
    finally:
        for s, handler in old.items():
            signal.signal(s, handler)
    code = proc.returncode
    found, why = _pick(before, _tasks(h, root), task)
    report = {"verdict": "cancelled" if stop else "incomplete", "task": None, "task_root": None,
              "exit_code": code if code >= 0 else None, "signal": -code if code < 0 else None,
              "seconds": round(time.time() - began, 1),
              "problems": ([f"the supervisor was stopped by {signal.Signals(stop[0]).name}"] if stop else [])
              + ([why] if why else []), "note": ""}
    if why:
        return report
    base, slug = found[0]
    report.update(task=slug, task_root=base)
    if stop:
        return report
    if h.cancelled(base, slug):
        report["verdict"] = "cancelled"
        return report
    report["problems"] = h.done_problems(Path(base), slug)
    if not report["problems"]:
        report["verdict"] = "complete"
        md = h._dir(base, slug) / "evidence.md"
        if not md.exists() or md.stat().st_mtime < began:  # a note only: evidence.md never decides the verdict
            report["note"] = "`herd done` was not run; the evidence passes the rules `herd done` applies"
    return report


USAGE = "usage: herd supervise [--task SLUG] [--json] [--grace S] -- <agent command...>"


def main(h, root, args):
    if "--" not in args or args.index("--") == len(args) - 1:
        print(USAGE, file=sys.stderr)
        return 2
    opts, argv = args[:args.index("--")], args[args.index("--") + 1:]
    as_json = "--json" in opts
    opts = [a for a in opts if a != "--json"]
    try:
        task, opts = h._opt(opts, "--task")
        grace, opts = h._opt(opts, "--grace")
        grace = 10.0 if grace is None else float(grace)
        if opts:
            raise ValueError(f"unexpected argument `{opts[0]}`")
    except (h.UsageError, ValueError) as e:
        print(f"herd supervise: {e}\n{USAGE}", file=sys.stderr)
        return 2
    try:
        report = run(h, root, argv, task=task, grace=grace)
    except OSError as e:
        print(f"herd supervise: could not start `{argv[0]}`: {e}", file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(report))
    else:
        how = f"exit code {report['exit_code']}" if report["signal"] is None else f"signal {report['signal']}"
        print(f"herd supervise: the agent ended with {how} after {report['seconds']} s")
        if report["task"]:
            print(f"task: {report['task']} ({report['task_root']})")
        print(f"verdict: {report['verdict']}")
        print("".join(f"  - {p}\n" for p in report["problems"]), end="")
        if report["note"]:
            print(f"note: {report['note']}")
    return EXIT[report["verdict"]]
