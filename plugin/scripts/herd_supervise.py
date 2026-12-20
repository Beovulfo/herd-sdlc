"""herd supervise (issues #382, #385): run a coding agent, wait for it, then decide from Herd's own state whether its
task is done. The verdict is never read from evidence.md, .herd/active, the agent's output or its exit code: it is
done_problems(), the rule `herd done` itself refuses with, recomputed after the agent exits.

Limits (issue #385): up to --attempts runs, one --max-minutes deadline over all of them, and a cost or token budget
read only from the agent's own structured output. A run stopped by a limit is never complete. Each attempt is
recorded in the task folder's supervise.json, which only the supervisor writes (GUARD_STATE).

Standard library only. Python 3.11+."""
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import herd_regression
from herd_regression import KILL, kill_group as _kill

EXIT = {"complete": 0, "incomplete": 1, "cancelled": 3}
LIMIT_EXIT = 4  # stopped by --max-minutes, --max-cost or --max-tokens
LIMITS = ("time-limit", "cost-limit", "token-limit")
PROMPT = "{prompt}"  # replaced in the agent command by --prompt, then by the next attempt's brief
TOKEN_KEYS = ("input_tokens", "output_tokens")  # codex exec --json: cached input is part of input, reasoning of output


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


def _wait(proc, stop, grace, limit=lambda: None):
    """Wait for the agent. Once the supervisor is stopped (a signal in `stop`) or `limit()` names a limit, SIGTERM
    the group, then SIGKILL it after `grace` seconds. Whatever the agent left running in its group (a background job
    that could still edit the tree) is killed once it ends, before the verdict is read."""
    deadline = None
    while proc.poll() is None:
        if not stop and (why := limit()):
            stop.append(why)
            _kill(proc, signal.SIGTERM)
        if stop and deadline is None:
            deadline = time.monotonic() + grace
        if deadline is not None and time.monotonic() > deadline:
            _kill(proc, KILL)
            proc.wait()
            break
        time.sleep(0.05)
    _kill(proc, KILL)  # what is left of the group after the agent itself ended


def _pick(before, after, task):
    """(the task keys found, the problem when there is not exactly one)."""
    if task:
        found = [k for k in after if k[1] == task]
        return found, "" if found else f"no Herd task `{task}` here or in this checkout's worktrees"
    def done_before(k):  # done before the run, and not done again since: re-verifying it is not this run's work
        old = {f[0]: f for f in before.get(k, ())}.get("evidence.md")
        return old is not None and old in after[k]
    found = [k for k, v in after.items() if before.get(k) != v and not done_before(k)]
    if not found:
        return found, "no Herd task was started or changed during the run"
    if len(found) > 1:
        return found, ("several Herd tasks changed during the run (" + ", ".join(k[1] for k in found)
                       + "): pass --task SLUG")
    return found, ""


class Usage:
    """What the agent reported about its own cost, from its structured output only: Claude Code's
    `--output-format json` or `stream-json` (`total_cost_usd`) and `codex exec --json` (`turn.completed` usage)."""

    def __init__(self):
        self.cost, self.tokens = None, None

    def line(self, text):
        try:
            ev = json.loads(text)
        except ValueError:
            return
        if not isinstance(ev, dict):
            return
        cost = ev.get("total_cost_usd")
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            self.cost = float(cost)  # cumulative for the agent's run: the last one counts
        usage = ev.get("usage")
        if ev.get("type") == "turn.completed" and isinstance(usage, dict):
            self.tokens = (self.tokens or 0) + sum(v for k in TOKEN_KEYS if isinstance(v := usage.get(k), int))


def _read(stream, usage, echo):
    """Drain the agent's output to the end: a reader that stopped would block the agent on a full pipe."""
    for raw in iter(stream.readline, b""):
        text = raw.decode("utf-8", "replace")
        if echo is not None:
            try:
                echo.write(text)
                echo.flush()
            except UnicodeEncodeError:  # a console that cannot show it (ascii, cp1252)
                enc = getattr(echo, "encoding", None) or "ascii"
                echo.write(text.encode(enc, "replace").decode(enc))
            except (OSError, ValueError):  # the console is gone: keep draining
                echo = None
        usage.line(text)


def _total(attempts, key):
    vals = [a[key] for a in attempts]
    return None if any(v is None for v in vals) else round(sum(vals), 6)


class NoStart(Exception):
    """The agent command could not start."""


class _Cancelled(Exception):
    """SIGINT or SIGTERM while no agent runs (checking the task, running the acceptance tests)."""


def _attempt(cwd, argv, grace, echo, limit_of, live):
    """Run one attempt in its own process group. Returns (record, the stop: a signal number, a limit name or None).
    NoStart when argv cannot start. `live` lets the supervisor's signal handler stop this agent."""
    usage, began = Usage(), time.time()
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=None if echo is not None else subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        raise NoStart(e) from None
    reader = threading.Thread(target=_read, args=(proc.stdout, usage, echo), daemon=True)
    reader.start()
    stop = []
    live.update(proc=proc, stop=stop)
    try:
        _wait(proc, stop, grace, lambda: limit_of(usage))
    finally:
        live.update(proc=None, stop=None)
    reader.join(2)  # ponytail: a child that keeps stdout open past the kill is left to the daemon thread
    if not reader.is_alive():
        proc.stdout.close()
    code = proc.returncode
    rec = {"start": _stamp(began), "end": _stamp(time.time()), "exit_code": code if code >= 0 else None,
           "signal": -code if code < 0 else None, "seconds": round(time.time() - began, 1),
           "cost_usd": usage.cost, "tokens": usage.tokens, "problems": [], "stop_reason": None}
    return rec, (stop[0] if stop else None)


def _stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _write_json(path, data):
    try:
        path.write_text(json.dumps(data, indent=2) + "\n")
    except OSError as e:  # the verdict stands: only the record is lost
        print(f"herd supervise: could not write {path.name}: {e}", file=sys.stderr)


def _write_record(h, base, slug, report):
    _write_json(h._dir(base, slug) / "supervise.json",
                {k: report[k] for k in ("verdict", "stop_reason", "limits", "cost_usd", "tokens", "cost_note",
                                        "attempts")})


def run(h, root, argv, task=None, grace=10.0, stdio=None, attempts=1, max_minutes=None, max_cost=None,  # noqa: C901
        max_tokens=None, prompt=None, acceptance=None, acceptance_cmd=None, acceptance_ids=None):
    """Run argv up to `attempts` times and return the report (a dict). NoStart when argv cannot start. SIGINT and
    SIGTERM stop the agent, or, while none runs, end the run as cancelled.

    `{prompt}` in argv is replaced by `prompt` on the first attempt and by the resume brief (retry_prompt) on later
    ones, which run in the task's checkout. With `acceptance` (a folder outside the repository), an attempt whose
    done_problems() is empty is complete only when `acceptance_cmd` passes in a copy of the tree with that folder's
    files written over it (issue #386); with `acceptance_ids`, each listed test must pass in its report (#415). A stop by a limit ends the run with that stop reason, and the verdict is
    never complete."""
    live = {"proc": None, "stop": None}

    def on_signal(signum, _frame):  # installed for the whole run: an agent is stopped, anything else is cancelled
        if live["proc"] is None:
            raise _Cancelled(signum)
        if not live["stop"]:
            live["stop"].append(signum)
            _kill(live["proc"], signal.SIGTERM)

    old = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        return _run(h, root, argv, task, grace, stdio, attempts, max_minutes, max_cost, max_tokens, prompt,
                    acceptance, acceptance_cmd, live, acceptance_ids)
    finally:
        for s, handler in old.items():
            signal.signal(s, handler)


def _run(h, root, argv, task, grace, stdio, attempts, max_minutes, max_cost, max_tokens, prompt,
         acceptance, acceptance_cmd, live, acceptance_ids=None):
    began = time.time()
    run = {"before": _tasks(h, root), "began": began, "task": task, "acceptance": acceptance,
           "acceptance_cmd": acceptance_cmd, "acceptance_ids": acceptance_ids, "max_cost": max_cost, "max_tokens": max_tokens, "attempts": attempts,
           "deadline": None if max_minutes is None else time.monotonic() + max_minutes * 60, "cost": 0.0, "tokens": 0.0}
    echo = None if stdio == subprocess.DEVNULL else stdio or sys.stdout
    limits = {k: v for k, v in (("attempts", attempts), ("max_minutes", max_minutes), ("max_cost", max_cost),
                                ("max_tokens", max_tokens)) if v is not None}
    report = {"verdict": "incomplete", "task": None, "task_root": None, "exit_code": None, "signal": None,
              "seconds": 0.0, "problems": [], "note": "", "stop_reason": None, "limits": limits,
              "cost_usd": None, "tokens": None, "cost_note": "", "acceptance": None, "attempts": []}

    def limit_of(usage):
        if run["deadline"] is not None and time.monotonic() >= run["deadline"]:
            return "time-limit"
        if max_tokens is not None and usage.tokens is not None and run["tokens"] + usage.tokens > max_tokens:
            return "token-limit"
        return None

    cwd, text = root, prompt or ""
    for n in range(1, attempts + 1):
        try:
            rec, stop = _attempt(cwd, [a.replace(PROMPT, text) for a in argv], grace, echo, limit_of, live)
            rec["attempt"] = n
            report["attempts"].append(rec)
            report.update(exit_code=rec["exit_code"], signal=rec["signal"])
            run["cost"] += rec["cost_usd"] or 0
            run["tokens"] += rec["tokens"] or 0
            _judge(h, root, run, report, rec, stop)
            if rec["stop_reason"] is not None:
                break
            cwd = report["task_root"] or cwd
            text = retry_prompt(h, report["task_root"], report["task"], report, prompt or "")
        except _Cancelled as c:  # a signal while no agent ran: checking the task, the acceptance tests
            probs = [f"the supervisor was stopped by {signal.Signals(c.args[0]).name}"]
            if report["attempts"]:
                report["attempts"][-1].update(problems=probs, stop_reason="cancelled")
            report.update(verdict="cancelled", problems=probs, stop_reason="cancelled",
                          seconds=round(time.time() - began, 1))
            if report["task"]:
                _write_record(h, report["task_root"], report["task"], report)
            break
    return report


def _judge(h, root, run, report, rec, stop):  # noqa: C901
    """Decide one attempt from Herd's own state: fill rec's problems and stop reason, and the report."""
    limits, deadline = report["limits"], run["deadline"]
    if stop is None and run["max_cost"] is not None and rec["cost_usd"] is not None and run["cost"] > run["max_cost"]:
        stop = "cost-limit"
    if stop is None and run["max_tokens"] is not None and run["tokens"] > run["max_tokens"]:
        stop = "token-limit"
    found, why = _pick(run["before"], _tasks(h, root), run["task"] or report["task"])
    cancelled = isinstance(stop, int)
    probs = ([f"the supervisor was stopped by {signal.Signals(stop).name}"] if cancelled else []) + (
        [why] if why else [])
    verdict = "cancelled" if cancelled else "incomplete"
    if not why:
        base, slug = found[0]
        report.update(task=slug, task_root=base)
        if not cancelled and h.cancelled(base, slug):
            verdict = "cancelled"
        elif not cancelled:
            left = None if deadline is None else max(0.01, deadline - time.monotonic())
            regression = {}
            probs = h.done_problems(Path(base), slug, check_regression=stop is None,
                                    regression_timeout=left, regression_result=regression)
            if regression:
                rec["regression"] = regression
            if stop is None and deadline is not None and time.monotonic() >= deadline:
                stop = "time-limit"
            if not probs and stop is None and run["acceptance"]:
                left = None if deadline is None else max(1.0, deadline - time.monotonic())
                acc = accept(base, run["acceptance"], run["acceptance_cmd"],
                             timeout=min(left or ACCEPT_TIMEOUT, ACCEPT_TIMEOUT), ids=run["acceptance_ids"], zero_tests=h.ran_zero_tests)
                _write_json(h._dir(base, slug) / "acceptance.json", acc)
                report["acceptance"] = acc
                rec["acceptance"] = {k: acc[k] for k in ("passed", "exit_code", "failing", "missing")}
                probs = [p for p in [accept_problem(acc)] if p]
            if not probs and stop is None:
                verdict = "complete"
                md = h._dir(base, slug) / "evidence.md"
                if not md.exists() or md.stat().st_mtime < run["began"]:  # a note only: never decides the verdict
                    report["note"] = "`herd done` was not run; the evidence passes the rules `herd done` applies"
    if stop in LIMITS:
        probs = probs + [f"stopped by {stop} ({_limit_text(stop, limits)})"]
    rec["problems"] = probs
    n = rec["attempt"]
    previous = report["attempts"][-2]["problems"] if n > 1 else None
    if verdict != "incomplete" or stop is not None:
        rec["stop_reason"] = stop if stop in LIMITS else verdict if verdict != "incomplete" else "cancelled"
    elif deadline is not None and time.monotonic() >= deadline:  # no time left for another attempt
        rec["stop_reason"] = "time-limit"
        probs.append(f"stopped by time-limit ({_limit_text('time-limit', limits)})")
    elif probs == previous:
        rec["stop_reason"] = "no-progress"
    elif n == run["attempts"]:
        rec["stop_reason"] = "attempts"
    report.update(verdict=verdict, problems=probs, stop_reason=rec["stop_reason"])
    report["cost_usd"] = _total(report["attempts"], "cost_usd")
    report["tokens"] = _total(report["attempts"], "tokens")
    report["seconds"] = round(time.time() - run["began"], 1)
    report["cost_note"] = _cost_note(report, run["max_cost"], run["max_tokens"])
    if report["task"]:
        _write_record(h, report["task_root"], report["task"], report)


def _limit_text(stop, limits):
    return {"time-limit": f"--max-minutes {limits.get('max_minutes')}",
            "cost-limit": f"--max-cost {limits.get('max_cost')}",
            "token-limit": f"--max-tokens {limits.get('max_tokens')}"}[stop]


def _cost_note(report, max_cost, max_tokens):
    notes = []
    if report["cost_usd"] is None and max_cost is not None:
        notes.append("cost: unknown (the agent printed no `total_cost_usd`, as Claude Code's --output-format json "
                     "does): the --max-cost limit was not enforced")
    if report["tokens"] is None and max_tokens is not None:
        notes.append("tokens: unknown (the agent printed no `turn.completed` usage, as `codex exec --json` does): "
                     "the --max-tokens limit was not enforced")
    return "; ".join(notes)


def exit_code(report):
    return LIMIT_EXIT if report["stop_reason"] in LIMITS else EXIT[report["verdict"]]


USAGE = ("usage: herd supervise [--task SLUG] [--json] [--grace S] [--attempts N] [--max-minutes M] "
         "[--max-cost USD | --max-tokens T] [--acceptance DIR --acceptance-cmd CMD [--acceptance-ids FILE]] [--prompt TEXT] "
         "-- <agent command, {prompt} where the prompt goes...>")


def _number(h, opts, flag, kind, least):
    value, opts = h._opt(opts, flag)
    if value is None:
        return None, opts
    try:
        n = kind(value)
    except ValueError:
        raise ValueError(f"`{flag} {value}` needs a number")
    if n < least or n != n:
        raise ValueError(f"`{flag} {value}` must be at least {least}")
    return n, opts


def main(h, root, args):  # noqa: C901 - one branch per option
    if "--" not in args or args.index("--") == len(args) - 1:
        print(USAGE, file=sys.stderr)
        return 2
    opts, argv = args[:args.index("--")], args[args.index("--") + 1:]
    as_json = "--json" in opts
    opts = [a for a in opts if a != "--json"]
    try:
        task, opts = h._opt(opts, "--task")
        prompt, opts = h._opt(opts, "--prompt")
        grace, opts = _number(h, opts, "--grace", float, 0)
        attempts, opts = _number(h, opts, "--attempts", int, 1)
        minutes, opts = _number(h, opts, "--max-minutes", float, 0)
        cost, opts = _number(h, opts, "--max-cost", float, 0)
        tokens, opts = _number(h, opts, "--max-tokens", int, 1)
        adir, opts = h._opt(opts, "--acceptance")
        acmd, opts = h._opt(opts, "--acceptance-cmd")
        aids, opts = h._opt(opts, "--acceptance-ids")
        if opts:
            raise ValueError(f"unexpected argument `{opts[0]}`")
        if (adir is None) != (acmd is None):
            raise ValueError("--acceptance and --acceptance-cmd go together")
        if aids is not None:
            if adir is None:
                raise ValueError("--acceptance-ids goes with --acceptance and --acceptance-cmd")
            if Path(aids).resolve().is_relative_to(Path(root).resolve()):
                raise ValueError(f"--acceptance-ids {aids} is inside the repository: keep it outside, with the tests")
            try:
                aids = read_ids(aids)
            except OSError as e:
                raise ValueError(f"--acceptance-ids {aids}: {e.strerror or e}") from None
        if adir is not None:
            adir = Path(adir).resolve()
            if not adir.is_dir():
                raise ValueError(f"--acceptance {adir} is not a folder")
            if adir.is_relative_to(Path(root).resolve()):
                raise ValueError(f"--acceptance {adir} is inside the repository: the agent could read it; keep the "
                                 "acceptance tests outside")
        if cost is not None and tokens is not None:
            raise ValueError("give --max-cost or --max-tokens, not both")
        if (attempts or 1) > 1 and not any(PROMPT in a for a in argv):
            raise ValueError("--attempts above 1 needs {prompt} in the agent command: later attempts get the "
                             "resume brief there")
        if prompt is not None and not any(PROMPT in a for a in argv):
            raise ValueError("--prompt needs {prompt} in the agent command")
    except (h.UsageError, ValueError) as e:
        print(f"herd supervise: {e}\n{USAGE}", file=sys.stderr)
        return 2
    try:  # with --json, stdout holds the report alone: the agent's output goes to stderr
        report = run(h, root, argv, task=task, grace=10.0 if grace is None else grace, attempts=attempts or 1,
                     max_minutes=minutes, max_cost=cost, max_tokens=tokens, prompt=prompt, acceptance=adir,
                     acceptance_cmd=acmd, acceptance_ids=aids, stdio=sys.stderr if as_json else None)
    except NoStart as e:
        print(f"herd supervise: could not start `{argv[0]}`: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"herd supervise: stopped by an error after the agent ran: {e}", file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(report))
    else:
        print_report(report)
    return exit_code(report)


def print_report(report):
    for a in report["attempts"]:
        how = f"exit code {a['exit_code']}" if a["signal"] is None else f"signal {a['signal']}"
        cost = f", cost {a['cost_usd']} USD" if a["cost_usd"] is not None else ""
        tokens = f", {a['tokens']} tokens" if a["tokens"] is not None else ""
        print(f"herd supervise: attempt {a['attempt']}: the agent ended with {how} after {a['seconds']} s{cost}{tokens}")
    if report["task"]:
        print(f"task: {report['task']} ({report['task_root']})")
    print(f"verdict: {report['verdict']}")
    print("".join(f"  - {p}\n" for p in report["problems"]), end="")
    if report["stop_reason"] not in (None, "complete", "cancelled"):
        print(f"stop reason: {report['stop_reason']}")
    total = "unknown" if report["cost_usd"] is None else f"{report['cost_usd']} USD"
    print(f"cost: {total}" + (f", tokens: {report['tokens']}" if report["tokens"] is not None else ""))
    if report["cost_note"]:
        print(f"note: {report['cost_note']}")
    if report["acceptance"]:
        acc = report["acceptance"]
        print(f"acceptance: {'passed' if acc['passed'] else 'failed'} (`{acc['command']}`, exit {acc['exit_code']}; "
          f"{acc.get('coverage') or 'which tests ran is not checked'})")
    if report["note"]:
        print(f"note: {report['note']}")


# ---- resume (issue #384) ----------------------------------------------------------------------------------------

def _git_ok(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True).returncode == 0


def resume_brief(h, root, slug, done_ok=False, failing=()):  # noqa: C901 - one refusal per unsafe state
    """(the continuation prompt, None) when task `slug` can be resumed in the checkout `root`, else (None, why).
    Read-only. done_ok: a task `herd done` finished is resumed through `herd reopen` (supervise, after its acceptance
    tests failed; `failing` names them, never their source)."""
    d = h._dir(root, slug)
    if not (d / "task.toml").exists():
        return None, f"no task {slug} in {root}"
    if h.cancelled(root, slug):
        return None, f"task {slug} was cancelled: start a new task with `herd init`"
    try:
        start = json.loads((d / "start.json").read_text())
        if not isinstance(start, dict):
            raise ValueError("not a JSON object")
        ev, task = h.load_evidence(root, slug), h.load_task(root, slug)
        h.load_notes(root, slug)
    except h.STATE_ERRORS as e:
        return None, (f"the state of task {slug} is lost or unreadable ({e}): cancel it (`herd cancel {slug}`) and "
                      "start a new task")
    active = h.active_slug(root)
    done = active != slug and (d / "evidence.md").exists()
    if done and not done_ok:
        return None, f"task {slug} is done (`herd done` passed): nothing to resume; `herd reopen {slug}` to change it"
    if active != slug and not done:
        return None, f"task {slug} is not the active task here (.herd/active names {active or 'no task'})"
    if _git_ok(root, "rev-parse", "--git-dir"):
        want, here = h.task_branch_name(root, slug), h._branch(root)
        if _git_ok(root, "rev-parse", "--verify", "-q", f"refs/heads/{want}") and here != want:
            return None, f"this checkout is on {here}, and task {slug} works on {want}: run `git switch {want}` first"
        head = start.get("head")
        if head and not _git_ok(root, "cat-file", "-e", f"{head}^{{commit}}"):
            return None, (f"the commit task {slug} started from ({str(head)[:12]}) is gone, so red first cannot be "
                          "checked: cancel it and start a new task")
    try:
        probs = h.done_problems(Path(root), slug, check_regression=False)
        stale = ev is not None and h._stale(root, slug, ev)
    except h.STATE_ERRORS as e:
        return None, f"the evidence of task {slug} cannot be read ({e!r}): cancel it and start a new task"
    if ev is None:
        step = "design (no `herd verify` yet)"
        nxt = ("finish the criteria and checks in task.toml, run `herd status` and follow its Design and Build lines, "
               "then `herd verify` (the first verify must fail: red first)")
    elif done:
        step = "done, but the acceptance tests that `herd supervise` runs failed"
        nxt = f"`herd reopen {slug}`, fix the code, then `herd verify` and `herd done`"
    elif probs:
        step = "evidence (verified, not done)"
        nxt = "fix the open problems, then `herd verify` and `herd done`"
    else:
        step = "evidence (fresh and passing, `herd done` not run)"
        nxt = "`herd done`"
    lines = [f"Resume Herd task {slug} in {root}. It was started by an earlier session that stopped. Do not run "
             "`herd init` and do not start a new task: continue this one with Herd's run skill.",
             f"Goal: {task.get('goal', '')}", f"Route: {h._route_of(root, slug) or 'standard'}", f"Step reached: {step}",
             "Criteria:"]
    lines += ([f"- {r.get('id')}: {'stale' if stale else 'fresh'}, {r.get('status')}" for r in ev["results"]]
              if ev else ["- none verified yet"])
    shown = [] if done else probs
    lines += ["Open problems:"] + ([f"- {p}" for p in shown] or ["- none"])
    if failing:
        lines += ["Hidden acceptance tests that failed (names only; their source is not shown): "
                  + ", ".join(failing)]
    lines.append(f"Next: {nxt}")
    return "\n".join(lines), None


def brief_main(h, root, args):
    slug = h._slug_arg(root, args[:1])
    if len(args) > 1:
        print("usage: herd resume-brief [slug]", file=sys.stderr)
        return 2
    text, why = resume_brief(h, root, slug)
    if why:
        print(f"herd resume-brief: not safe to resume: {why}", file=sys.stderr)
        return 1
    print(text)
    return 0


def retry_prompt(h, base, slug, report, prompt):
    """The next attempt's prompt: the resume brief of the task, else the first prompt with what went wrong."""
    failing = (report.get("acceptance") or {}).get("failing") or ()
    if slug:
        text, why = resume_brief(h, base, slug, done_ok=True, failing=failing)
        if text:
            extra = [p for p in report["problems"] if p.startswith(("existing test regressed:", "regression "))]
            return text + ("\nRegression problems:\n" + "\n".join(extra) if extra else "")
        return f"{prompt}\n\nThe previous attempt left task {slug}, which cannot be resumed: {why}"
    return (f"{prompt}\n\nA previous attempt ended without a Herd task: "
            + "; ".join(report["problems"]))


# ---- acceptance (issue #386) ------------------------------------------------------------------------------------

SKIP = {".git", ".herd", "__pycache__", ".pytest_cache", ".ruff_cache"}  # as the herd-history scorer skips
FAILED = re.compile(r"^(?:FAIL|ERROR): (\S+)|^(?:FAILED|ERROR) ([^\s(]\S*?)(?: - .*)?$", re.M)  # unittest, pytest
ACCEPT_TIMEOUT = 900


def _files(base):
    out = {}
    for cur, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for f in sorted(files):
            full = Path(cur) / f
            out[full.relative_to(base).as_posix()] = full
    return out


def _special(path):
    """A named pipe, socket or device: nothing a test reads, and copytree cannot copy it."""
    return not path.is_symlink() and path.exists() and not (path.is_file() or path.is_dir())


def dir_hash(adir):
    """sha256 of DIR's file names and bytes: which acceptance tests the verdict used."""
    digest = hashlib.sha256()
    for rel, path in sorted(_files(adir).items()):
        digest.update(rel.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


REPORT_ENV = "HERD_ACCEPTANCE_REPORT"  # where the acceptance command writes its per-test report (JUnit XML or JSON)


def _norm(test_id):
    """One spelling for unittest ids (pkg.mod.Class.test) and pytest ids (pkg/mod.py::Class::test)."""
    return re.sub(r"\.py(?=::|$)", "", test_id.strip()).replace("::", ".").replace("/", ".")


def read_ids(path):
    """The required hidden test ids of --acceptance-ids: one per line, # comments and blank lines skipped."""
    ids = [line.split("#", 1)[0].strip() for line in Path(path).read_text().splitlines()]
    ids = [i for i in ids if i]
    if not ids:
        raise ValueError(f"--acceptance-ids {path} lists no test ids")
    return ids


def _required(report_path, ids):
    """Issue #415: each required id must have passed in the command's per-test report. Returns (missing, note)."""
    if not Path(report_path).exists():
        return list(ids), (f"the command wrote no per-test report to ${REPORT_ENV}, so the required hidden tests "
                           "cannot be shown to have run")
    try:
        raw = Path(report_path).read_text()
        results = herd_regression._read_report(Path(report_path), "junit" if raw.lstrip().startswith("<") else "json")
    except (OSError, ValueError, SyntaxError) as e:
        return list(ids), (f"no readable per-test report at ${REPORT_ENV} ({' '.join(str(e).split())[:120]}), so the "
                           "required hidden tests cannot be shown to have run")
    seen = {_norm(k): v for k, v in results.items()}
    missing = [i for i in ids if seen.get(_norm(i)) != "passed"]
    return missing, f"{len(ids) - len(missing)} of {len(ids)} required hidden tests passed"


def accept(root, adir, cmd, timeout=ACCEPT_TIMEOUT, ids=None, zero_tests=None):
    """Copy the working tree of `root` (no .git, no .herd) to a temporary folder, write the files of `adir` over it,
    run `cmd` there and delete the copy. `root` is never written. Returns the record for acceptance.json. With
    `ids`, the command must write a per-test report to $HERD_ACCEPTANCE_REPORT in which every id passed (#415);
    `zero_tests` (herd.ran_zero_tests) refuses a passing run whose output says no test ran."""
    with tempfile.TemporaryDirectory(prefix="herd-acceptance-") as tmp:
        work = Path(tmp) / "work"
        shutil.copytree(root, work, symlinks=True, ignore=lambda d, names: [n for n in names if n in SKIP
                                                                            or _special(Path(d) / n)])
        for rel, src in _files(adir).items():
            cur = work
            for part in Path(rel).parts:  # a link the agent left, as a folder or the file, must not carry the
                cur = cur / part          # test outside the copy (into the checkout itself, for one)
                if cur.is_symlink():
                    cur.unlink()
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, work / rel)
        report_path = Path(tmp) / "report"
        proc = subprocess.Popen(cmd, shell=True, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True,
                                env=dict(os.environ, **{REPORT_ENV: str(report_path)}))
        try:
            out, code = proc.communicate(timeout=timeout)[0], proc.returncode
        except subprocess.TimeoutExpired:
            code, out = None, ""
        finally:
            _kill(proc)  # the command's children too, before the copy is deleted
            proc.wait()
            proc.stdout.close()
        missing, coverage = _required(report_path, ids) if ids else ([], None)
    failing = sorted({a or b for a, b in FAILED.findall(out)})
    zero = code == 0 and zero_tests is not None and zero_tests(out)
    return {"at": _stamp(time.time()), "dir_sha256": dir_hash(adir), "command": cmd, "exit_code": code,
            "passed": code == 0 and not missing and not zero, "failing": failing, "timed_out": code is None,
            "zero_tests": zero, "required": list(ids or []), "missing": missing,
            "coverage": coverage or ("ran zero tests" if zero else "which tests ran is not checked (no --acceptance-ids)")}


def accept_problem(acc):
    if acc["passed"]:
        return None
    if acc["timed_out"]:
        return "the acceptance tests did not finish in time"
    if acc.get("missing") and acc["exit_code"] == 0:
        return (f"required hidden acceptance tests did not pass or did not run: {', '.join(acc['missing'][:10])} "
                f"({acc['coverage']})")
    if acc.get("zero_tests"):
        return "the acceptance command ran zero tests (or skipped every test), so it proves nothing"
    if acc["failing"]:
        return "hidden acceptance tests failed: " + ", ".join(acc["failing"])
    return f"the acceptance command exited {acc['exit_code']}; no failing test names were found in its output"


# ---- the Stop hook (issue #383, measure first) ---------------------------------------------------------------------

def stop_record(h, hook):
    """Never blocks: with an active task, append one line to its stops.jsonl (the session, whether `herd done` was
    tried and refused, and the open problems from stored evidence: 1 when there is none or it is stale, else the
    failing criteria). The evals count early stops from it before blocking is decided. No task: nothing written."""
    hook = hook if isinstance(hook, dict) else {}
    root = h._active_root(hook)
    slug = h.active_slug(root) if root else None
    if not slug or not (h._dir(root, slug) / "task.toml").exists() or h.cancelled(root, slug):
        return None
    d, ev = h._dir(root, slug), h.load_evidence(root, slug)
    stale = ev is not None and h._stale(root, slug, ev)
    rec = {"at": h.now(), "host": "codex" if os.environ.get("HERD_HOST") == "codex" else "claude",
           "session": hook.get("session_id"), "task": slug, "done_tried": (d / "done-refused").exists(),
           "evidence": "none" if ev is None else "stale" if stale else "fresh",
           "problems": 1 if ev is None or stale else sum(r.get("status") == "failing" for r in ev["results"]),
           "stop_hook_active": bool(hook.get("stop_hook_active"))}
    with open(d / "stops.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec
