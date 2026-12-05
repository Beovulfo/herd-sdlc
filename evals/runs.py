"""Stored runs: a run_leg run (run-N.jsonl with run-N/work) read as data. Scorers read through this module only.

A scorer reads the Bash calls, the tool results and the .herd state of a run. It never reads the assistant's text,
so the wording of the agent cannot change a verdict.
"""
import json
import math
import os
import shlex
import tomllib
from pathlib import Path


def read_events(path):
    """(events, problem) for a stream-json log: its JSON objects in order, and why the log is not usable (or None).
    Lines are split on \\n only: a JSON string may hold characters such as U+2028."""
    try:
        text = Path(path).read_bytes().decode("utf-8")
    except (OSError, ValueError):
        return [], "cannot be read as UTF-8 text"
    events = []
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            return events, f"line {n} is not JSON"
        if not isinstance(ev, dict):
            return events, f"line {n} is not a JSON object"
        events.append(ev)
    return events, None


def _blocks(ev):
    msg = ev.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


def _load(path, label, errors, loads):
    """The parsed file, None when absent or unusable (the reason goes to errors)."""
    if not path.exists():
        return None
    try:
        return loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError) as e:
        errors.append(f"{label}: {e}")
        return None


def _notes(path, errors):
    if not path.exists():
        return []
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, ValueError) as e:
        errors.append(f"notes.jsonl: {e}")
        return []
    notes = []
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            note = json.loads(line)
        except ValueError:
            errors.append(f"notes.jsonl line {n} is not JSON")
            continue
        if isinstance(note, dict):
            notes.append(note)
        else:
            errors.append(f"notes.jsonl line {n} is not a JSON object")
    return notes


def _task_entry(folder):
    errors = []
    return {"task": _load(folder / "task.toml", "task.toml", errors, tomllib.loads),
            "evidence": _load(folder / "evidence.json", "evidence.json", errors, json.loads),
            "notes": _notes(folder / "notes.jsonl", errors), "errors": errors}


def _as_number(value):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return float(value) if ok else 0.0


class Run:
    """One stored run: the log (run-N.jsonl) and its work folder (run-N/work). `problem` names why the log is unusable."""

    def __init__(self, log, work=None):
        self.log = Path(log)
        self.work = Path(work) if work is not None else self.log.with_suffix("") / "work"
        self.events, self.problem = read_events(self.log)

    @property
    def result(self):
        """The last event of type result, or None when the log has none (the run did not finish)."""
        for ev in reversed(self.events):
            if ev.get("type") == "result":
                return ev
        return None

    @property
    def cost_usd(self):
        return _as_number((self.result or {}).get("total_cost_usd"))

    @property
    def model(self):
        """The model named by the system init event, or None."""
        for ev in self.events:
            if ev.get("type") == "system" and ev.get("subtype") == "init":
                return ev.get("model") if isinstance(ev.get("model"), str) else None
        return None

    def tool_calls(self):
        """Every tool call in order: {name, input, result (text), is_error}. A call with no result is an error."""
        calls, results = [], {}
        for ev in self.events:
            for b in _blocks(ev):
                if b.get("type") == "tool_use":
                    calls.append((b.get("id"), {"name": b.get("name"),
                                                "input": b.get("input") if isinstance(b.get("input"), dict) else {}}))
                elif b.get("type") == "tool_result":
                    results[b.get("tool_use_id")] = b
        out = []
        for call_id, call in calls:
            got = results.get(call_id)
            call["result"] = _text(got.get("content")) if got else ""
            call["is_error"] = bool(got.get("is_error")) if got else True
            out.append(call)
        return out

    def herd_tasks(self):
        """{slug: {task, evidence, notes, errors}} from work/.herd/tasks/<slug>/. Empty when there is no .herd.
        A malformed file is recorded in errors, never raised."""
        base = self.work / ".herd" / "tasks"
        if not base.is_dir():
            return {}
        return {d.name: _task_entry(d) for d in sorted(base.iterdir()) if d.is_dir()}


def herd_command(call):
    """The herd subcommand a Bash call runs (`python3 .../herd.py init` gives "init"), or None."""
    if call.get("name") != "Bash" or not isinstance(call.get("input", {}).get("command"), str):
        return None
    command = call["input"]["command"]
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    for i in range(1, len(tokens) - 1):
        if tokens[i].endswith("herd.py") and os.path.basename(tokens[i - 1]).startswith("python"):
            return tokens[i + 1]
    return None
