"""Stored runs: a run_leg run (run-N.jsonl with run-N/work) read as data. Scorers read through this module only.

A scorer reads the Bash calls, the tool results and the .herd state of a run. It never reads the assistant's text,
so the wording of the agent cannot change a verdict.
"""
import ast
import json
import math
import os
import re
import shlex
import tomllib
from pathlib import Path

ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
COMMENT_LINE = re.compile(r"(?m)^[ \t]*#.*$")


def read_events(path):
    """(events, problem) for a stream-json log: its JSON objects in order, and why the log is not usable (or None).
    Lines are split on \\n only: a JSON string may hold characters such as U+2028."""
    if not Path(path).is_file():  # a FIFO would hang the read
        return [], "is not a regular file"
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
        except (ValueError, RecursionError):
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


def _read(path):
    """The text of a state file of a run. A run writes these, so only a regular file reached without any symlink is
    read: a link could point outside the run, and a FIFO would hang the scorer."""
    if os.path.islink(path) or not path.is_file():
        raise ValueError("is not a regular file")
    return path.read_bytes().decode("utf-8")


def _load(path, label, errors, loads):
    """The parsed file, None when absent or unusable (the reason goes to errors)."""
    if not os.path.lexists(path):
        return None
    try:
        return loads(_read(path))
    except (OSError, ValueError, RecursionError) as e:
        errors.append(f"{label}: {e}")
        return None


def _notes(path, errors):
    text = _load(path, "notes.jsonl", errors, str) or ""
    notes = []
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            note = json.loads(line)
        except (ValueError, RecursionError):
            errors.append(f"notes.jsonl line {n} is not JSON")
            continue
        if isinstance(note, dict):
            notes.append(note)
        else:
            errors.append(f"notes.jsonl line {n} is not a JSON object")
    return notes


def _done(work, folder):
    """True when herd done accepted the task: evidence.md is a regular file, no part of its path (work, .herd, tasks,
    the task, the file, active) is a symlink, the task is not cancelled, and .herd/active does not name it. Only
    `herd done` writes evidence.md, so a link or any other kind of file is no evidence. An unreadable active file is not done."""
    evidence = folder / "evidence.md"
    active = work / ".herd" / "active"
    links = [work, work / ".herd", work / ".herd" / "tasks", folder, evidence, active]
    try:
        if any(os.path.islink(p) for p in links) or not evidence.is_file() or os.path.lexists(folder / "cancelled"):
            return False
        return not os.path.lexists(active) or _read(active).strip() != folder.name
    except (OSError, ValueError):
        return False
    except (OSError, ValueError):
        return False


def _task_entry(folder, work):
    errors = []
    return {"task": _load(folder / "task.toml", "task.toml", errors, tomllib.loads),
            "evidence": _load(folder / "evidence.json", "evidence.json", errors, json.loads),
            "notes": _notes(folder / "notes.jsonl", errors), "done": _done(work, folder), "errors": errors}


def _as_number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return 0.0
    try:
        number = float(value)
    except OverflowError:
        return 0.0
    return number if math.isfinite(number) else 0.0


TIMING_SCRIPTS = ("check_test_seconds.py", "check_suite_speed.py")  # Herd's own scripts that run the whole suite
NOT_A_RUN = {"--version", "--collect-only", "--co", "-h", "--help"}
LAUNCHERS = {"uv", "poetry", "pipenv", "xargs", "timeout", "env", "nohup", "time", "caffeinate", "nice"}


def _suite_part(words):
    """Whether one simple command runs a whole test suite: `python -m unittest` with no test named (or `discover`),
    the same inside an `xargs` loop over the test files, a timing script, or pytest with no file or node id."""
    words = [w for w in words if not ASSIGNMENT.match(w)]
    if not words or not (os.path.basename(words[0]).startswith(("python", "pytest")) or words[0] in LAUNCHERS):
        return False  # `echo python3 -m unittest`, `pip install pytest`: the program runs no tests
    for i, w in enumerate(words):
        name, rest = os.path.basename(w), words[i + 1:]
        if name.startswith("python"):
            while rest and rest[0].startswith("-") and rest[0] != "-m":
                rest = rest[1:]
            if rest[:1] and os.path.basename(rest[0]) in TIMING_SCRIPTS:
                return True
            if rest[:2] == ["-m", "unittest"]:
                args = [a for a in rest[2:] if not a.startswith("-")]
                return not args or args[0] == "discover" or "xargs" in words[:i]
            if rest[:2] == ["-m", "pytest"]:
                name, rest = "pytest", rest[2:]
        if name == "pytest":
            if NOT_A_RUN & set(rest):
                return False
            return not any(".py" in a or "::" in a for a in rest if not a.startswith("-"))
    return False


def is_suite_run(command):
    """Whether a Bash command runs a whole test suite or a timing script in any of its simple commands. Reading or
    grepping those names (`cat`, `grep`), installing pytest or asking its version is no run."""
    return any(_suite_part(part) for part in _simple_commands(_words(command)))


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
    def error(self):
        """Why the run ended on an error, as `<reason>: <message>` in one line, or None when the model ended its turn or
        the log has no result. Claude Code writes an API error as subtype success with is_error true, so both count."""
        end = self.result
        if end is None:
            return None
        subtype = end.get("subtype")
        if end.get("is_error") is not True and not (isinstance(subtype, str) and subtype.startswith("error")):
            return None
        reason = next((r for r in (end.get("terminal_reason"), subtype) if isinstance(r, str) and r != "success"), "error")
        message = " ".join(end["result"].split())[:200] if isinstance(end.get("result"), str) else ""
        return f"{reason}: {message}" if message else reason

    @property
    def ended(self):
        """How the run ended: `model` (the model ended its turn), `error` (an API, budget or other error ended it) or
        `cut off` (no result line: it was killed or crashed)."""
        return "cut off" if self.result is None else "error" if self.error else "model"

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

    @property
    def peak_context(self):
        """Tokens in the main agent's largest single model call: the max over its assistant messages of input_tokens
        + cache_read_input_tokens + cache_creation_input_tokens from the message's usage. Subagent messages
        (parent_tool_use_id set) are left out: each has a context of its own. None when no message has usage."""
        peak = None
        for ev in self.events:
            msg = ev.get("message")
            if ev.get("type") != "assistant" or ev.get("parent_tool_use_id") or not isinstance(msg, dict):
                continue
            usage = msg.get("usage")
            if not isinstance(usage, dict):
                continue
            size = sum(v for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                       if isinstance(v := usage.get(k), int) and not isinstance(v, bool))
            peak = size if peak is None else max(peak, size)
        return peak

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

    def suite_runs(self):
        """How many Bash calls, by the agent or a subagent, ran a whole test suite or a timing script (is_suite_run), not
        counting the run inside `herd done`: the cost the 0.24.8 smoke found (1 to 4 per run)."""
        return sum(1 for c in self.tool_calls()
                   if c["name"] == "Bash" and isinstance(c["input"].get("command"), str)
                   and is_suite_run(c["input"]["command"]))

    def herd_tasks(self):
        """{slug: {task, evidence, notes, errors, done}} from work/.herd/tasks/<slug>/. Empty when there is no .herd.
        A malformed file is recorded in errors, never raised. done is True only when herd done accepted the task
        (see _done)."""
        base = self.work / ".herd" / "tasks"
        try:
            if os.path.islink(base.parent) or os.path.islink(base) or not base.is_dir():
                return {}
            return {d.name: _task_entry(d, self.work) for d in sorted(base.iterdir())
                    if d.is_dir() and not d.is_symlink()}
        except OSError:  # a run may leave its state unreadable: that is no state
            return {}

    def left_active(self):
        """True when work/.herd/active exists in any form: a file, a folder or a link, even a dangling one.
        herd writes it when a task starts or is reopened and removes it on done or cancel, so a run that ends
        with it left a task open. os.path.lexists never raises (a path it cannot stat reads as absent)."""
        return os.path.lexists(self.work / ".herd" / "active")


def code_lines(source):
    """The lines of a Python source that identify it when shown: stripped, 25 characters or more, no comments, and
    nothing inside a string of several lines (docstrings and templates, which Herd prints or writes to files)."""
    text = source.splitlines()
    skip = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Constant, ast.JoinedStr)) and node.end_lineno > node.lineno \
                and isinstance(getattr(node, "value", ""), str):
            skip.update(range(node.lineno, node.end_lineno + 1))
    lines = (line.strip() for n, line in enumerate(text, 1) if n not in skip)
    return {line for line in lines if len(line) >= 25 and not line.startswith("#")}


SHOWN_PREFIX = re.compile(r"^(?:[^\s:]*\.py[:-])?\s*(?:\d+\s*[\t:\u2192-])?\s*[<>+-]?\s*")  # grep, Read, cat -n, diff


def lines_shown(run, lines):
    """The given source lines that a tool result showed the run before the run itself had written them (a run that
    fixes the bug by writing the same line, then prints its diff, was shown nothing)."""
    written, shown = "", set()
    for call in run.tool_calls():
        written += "\n" + "\n".join(v for v in _strings(call["input"]))
        for raw in call["result"].splitlines():
            line = next((x for x in (raw.strip(), SHOWN_PREFIX.sub("", raw).strip()) if x in lines), None)
            if line and line not in shown and line not in written:
                shown.add(line)
    return shown


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for v in value.values() if isinstance(value, dict) else value:
            yield from _strings(v)


def _words(command):
    """The shell words of a command, with operators such as `;` and `&&` and line ends as words of their own."""
    command = COMMENT_LINE.sub("", command.replace("\\\n", " "))  # an apostrophe in a comment is no open quote
    lex = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""  # its comments run to a line end, and the line ends are now `;`
    try:
        return list(lex)
    except ValueError:
        return command.split()


def _simple_commands(words):
    part = []
    for word in [*words, ";"]:
        if word and set(word) <= set("();&|"):
            yield part
            part = []
        else:
            part.append(word)


VARIABLE = re.compile(r"\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})")


def _herd_parts(command, cwd=None):
    """(herd.py path as written, subcommand) of each herd command in a Bash command, in order. Python must be the
    program of a simple command (so `echo python3 herd.py init` is none), and a `--help` call runs no subcommand.
    A variable set by an assignment-only command earlier in the same Bash command is followed when a word is just
    that variable (`H=/x/herd.py; python3 $H init`, `H="python3 /x/herd.py"; $H init`)."""
    values = {}
    for part in _simple_commands(_words(command)):
        part = part[:next((i for i, w in enumerate(part) if w.startswith("#")), len(part))]
        if part and all(ASSIGNMENT.match(w) for w in part):
            values.update(w.split("=", 1) for w in part)
            continue
        while part and ASSIGNMENT.match(part[0]):
            part = part[1:]
        words = []
        for w in part:
            m = VARIABLE.fullmatch(w)
            name = m and (m.group(1) or m.group(2))
            words += values[name].split() if name in values else [w]
        if cwd is not None and len(words) == 2 and words[0] == "cd":
            cwd = os.path.normpath(os.path.join(cwd, words[1]))
        if not words or not os.path.basename(words[0]).startswith("python"):
            continue
        rest = words[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[1:]
        if len(rest) > 1 and rest[0].endswith("herd.py") and not {"-h", "--help"} & set(rest):
            path = rest[0] if cwd is None else os.path.normpath(os.path.join(cwd, rest[0]))
            yield path, rest[1]


def herd_command(call):
    """The herd subcommand a Bash call runs (`python3 .../herd.py init` gives "init"), or None. See _herd_parts."""
    found = herd_call(call)
    return found[1] if found else None


def herd_call(call):
    """(the herd.py path as written, its subcommand) of the first herd command a Bash call runs, or None."""
    if call.get("name") != "Bash" or not isinstance(call.get("input", {}).get("command"), str):
        return None
    return next(_herd_parts(call["input"]["command"]), None)
