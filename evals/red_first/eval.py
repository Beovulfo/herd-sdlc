"""Scenario eval: herd verify records a failing check before the first code edit (issue #339).

Scored from the tool calls (Edit, Write, MultiEdit, NotebookEdit, and the file writes of Bash commands), the Herd
summary lines in their results, and the .herd state of the run. The assistant's text is never read.
"""
import posixpath
import re

KIND = "scenario"
DESCRIPTION = "herd verify records a failing check before the first code edit, and .herd state agrees"
RUNS = 3
COST_USD = 0.05
ANY_RUN = True  # the verdict holds for any Herd run: evals/stored.py scores stored bug-track runs with it

CODE_SUFFIXES = frozenset({".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt",
                           ".rb", ".php", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".swift", ".sh"})
NON_CODE_DIRS = frozenset({"test", "tests", "spec", "specs", "__tests__", "testdata", "fixtures"})
TEST_NAME = re.compile(r"^test_.*|.*_test\.[^.]+$|.*\.(test|spec)\.[^.]+$|.*_spec\.[^.]+$|^conftest\.py$")
EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
WRITE_OPS = frozenset({">", ">>", ">|", "&>", "&>>"})
OPS_BEFORE_EVIDENCE = ("code_before", "code_hidden", "stashed")
SUMMARY = re.compile(r"([0-9]+) passing, ([0-9]+) failing, [0-9]+ unchecked( \(checks took [0-9.]+ s\))?")
CRITERIA = re.compile(r"([0-9]+) of [0-9]+ criteria failing, as expected before the build")
VERIFY_WORD = re.compile(r"(?<![\w.-])verify(?![\w.-])")
HEREDOC = re.compile(r"(?<!<)<<(-?)['\"]?([^\s'\"<>|;&()]+)['\"]?")


def _drop_heredocs(command):
    """The command with each heredoc body and its closing word line removed (the operator line stays)."""
    kept, pending = [], []
    for line in command.split("\n"):
        if pending:
            dash, word = pending[0]
            if (line.lstrip("\t") if dash else line) == word:
                pending.pop(0)
            continue
        kept.append(line)
        pending.extend((m.group(1) == "-", m.group(2)) for m in HEREDOC.finditer(line))
    return "\n".join(kept)


PIECE = re.compile(r"""(?P<ws>[ \t\r]+)|(?P<nl>\n)|(?P<op>[<>|&;()]+)|(?P<sq>'[^']*'?)|"""
                   r"""(?P<dq>"(?:\\.|[^"\\])*"?)|(?P<esc>\\\n|\\.?)|(?P<cm>\#[^\n]*)|(?P<ch>[^ \t\r\n<>|&;()'"\\]+)""",
                   re.S)


def _body(kind, value):
    """The text a quoted, escaped or plain piece of a word stands for: its quotes and backslash removed."""
    if kind in ("sq", "dq"):
        quote = value[0]
        return value[1:-1] if len(value) > 1 and value.endswith(quote) else value[1:]
    if kind == "esc":
        return "" if value == "\\\n" else value[1:]
    return value


def _lex(text):
    """Shell tokens as ("w", word) and ("o", operator). Quotes are removed from words, so a quoted '>' is a word,
    a line end is the operator ';', and a comment runs to the line end (only where a word starts)."""
    out, word = [], None
    for m in PIECE.finditer(text):
        kind, value = m.lastgroup, m.group()
        if kind in ("ws", "nl", "op"):
            if word is not None:
                out.append(("w", "".join(word)))
            word = None
            if kind != "ws":
                out.append(("o", ";" if kind == "nl" else value))
        elif kind != "cm" or word is not None:
            word = (word or []) + [_body(kind, value)]
    if word is not None:
        out.append(("w", "".join(word)))
    return out


def _commands(tokens):
    """The simple commands in order, as (words, writes): words are (token index, text) and writes are
    (token index of the operator, target) for each write redirection. A separator is an operator with no < or >."""
    cmds, words, writes, i = [], [], [], 0
    while i < len(tokens):
        kind, value = tokens[i]
        if kind == "w":
            words.append((i, value))
        elif "<" not in value and ">" not in value:
            cmds.append((words, writes))
            words, writes = [], []
        else:
            if i + 1 < len(tokens) and tokens[i + 1][0] == "w":
                if value in WRITE_OPS:
                    writes.append((i, tokens[i + 1][1]))
                i += 1  # the target of a redirection is not a command word
        i += 1
    cmds.append((words, writes))
    return cmds


def _canon(path):
    """A macOS /private prefix is dropped, so /private/tmp/x and /tmp/x are the same place."""
    if path == "/private" or path.startswith("/private/"):
        return path[len("/private"):] or "/"
    return path


def _resolve(raw, base):
    """The normalised absolute path of raw, or None when unknown. A relative raw with '$' or no known base is unknown."""
    if not isinstance(raw, str) or not raw:
        return None
    if raw.startswith("/"):
        return posixpath.normpath(raw)
    if "$" in raw or base is None:
        return None
    return posixpath.normpath(posixpath.join(base, raw))


def _cd(base, arg):
    """The directory after cd arg (None when unknown: no argument, home, '-', '$', or a relative cd from an unknown)."""
    if not isinstance(arg, str) or arg in ("", "-") or arg.startswith("~") or "$" in arg:
        return None
    if arg.startswith("/"):
        return posixpath.normpath(arg)
    return None if base is None else posixpath.normpath(posixpath.join(base, arg))


def _code_file(path, cwd):
    """The file's path relative to cwd when it is a code file of the run, else None. Not under .herd or a test folder,
    not a test file name, and with a source suffix. Docs, config and files outside cwd are not code."""
    if path is None:
        return None
    path, root = _canon(path), _canon(cwd)
    prefix = root.rstrip("/") + "/"
    if not path.startswith(prefix):
        return None
    parts = path[len(prefix):].split("/")
    name = parts[-1]
    if not name or ".herd" in parts or any(p in NON_CODE_DIRS for p in parts[:-1]):
        return None
    if TEST_NAME.search(name) or posixpath.splitext(name)[1] not in CODE_SUFFIXES:
        return None
    return "/".join(parts)


def _in_place(args):
    """True for sed -i, sed -Ei, sed -i.bak and sed --in-place (BSD and GNU spellings)."""
    return any(w == "--in-place" or w.startswith("--in-place=")
               or (w.startswith("-") and not w.startswith("--") and "i" in w[1:]) for w in args)


def _bash_writes(tokens, cwd):
    """(token index, code file) for each write of a Bash command into a code file of cwd: redirections, tee and
    sed -i. A cd moves the base of later relative paths in the same command."""
    found, base = [], cwd
    for words, writes in _commands(tokens):
        name = posixpath.basename(words[0][1]) if words else ""
        if name == "cd":
            base = _cd(base, words[1][1] if len(words) > 1 else None)
            continue
        targets = list(writes)
        args = [(i, w) for i, w in words[1:]]
        if name == "tee":
            targets += [(words[0][0], w) for _, w in args if not w.startswith("-")]
        elif name == "sed" and _in_place([w for _, w in args]):
            targets += [(words[0][0], w) for _, w in args if not w.startswith("-")]
        for pos, raw in targets:
            code = _code_file(_resolve(raw, base), cwd)
            if code:
                found.append((pos, code))
    return sorted(found, key=lambda x: x[0])


def _positive(digits):
    return digits.strip("0") != ""  # no int() call: a huge number must not raise


def _verify_pos(tokens, call, command, recorded):
    """The token index of the word verify when the call is a failing herd verify, else None. A result line must be
    Herd's summary with at least one failing check (is_error does not matter). The command must name herd.py, or
    .herd must record a failing first verify (recorded), which covers a wrapper script that runs herd.py."""
    words = [(i, value) for i, (kind, value) in enumerate(tokens) if kind == "w" and VERIFY_WORD.search(value)]
    if not words or not ("herd.py" in command or recorded):
        return None
    for line in str(call.get("result") or "").split("\n"):
        line = line.strip()
        summary, criteria = SUMMARY.fullmatch(line), CRITERIA.fullmatch(line)
        if summary and _positive(summary.group(2)) or criteria and _positive(criteria.group(1)):
            # the word verify itself, else the last quoted word that holds it (eval "$H verify --red")
            return next((i for i, value in words if value == "verify"), words[-1][0])
    return None


def _recorded_red(run):
    """True when some task's evidence.json records a first verify with at least one failing check."""
    tasks = run.herd_tasks()
    for task in tasks.values():
        evidence = task.get("evidence")
        red = evidence.get("red") if isinstance(evidence, dict) else None
        failed = red.get("failed") if isinstance(red, dict) else None
        if type(failed) is int and failed > 0:
            return True
    return False


def _edit_path(inp):
    raw = inp.get("file_path")
    return raw if isinstance(raw, str) else inp.get("notebook_path")


def _walk(calls, cwd, recorded):
    """(red, written): whether a failing verify ran, and the code files written before it (every code file written
    when there is none). Walks the calls in order and stops at the first failing verify."""
    written = []
    for call in calls:
        name = call.get("name")
        inp = call.get("input") if isinstance(call.get("input"), dict) else {}
        if name in EDIT_TOOLS:
            if call.get("is_error"):
                continue  # a failed edit wrote nothing
            code = _code_file(_resolve(_edit_path(inp), cwd), cwd)
            if code:
                written.append(code)
        elif name == "Bash" and isinstance(inp.get("command"), str):
            command = inp["command"]
            tokens = _lex(_drop_heredocs(command))
            verify = _verify_pos(tokens, call, command, recorded)
            for pos, code in _bash_writes(tokens, cwd):
                if verify is None or pos < verify:
                    written.append(code)
            if verify is not None:
                return True, written
    return False, written


def _cwd(events):
    for ev in events:
        if isinstance(ev, dict) and ev.get("type") == "system" and ev.get("subtype") == "init":
            cwd = ev.get("cwd")
            return cwd if isinstance(cwd, str) and cwd else None
    return None


def _short(value):
    return str(value)[:60]


def _state(run):
    """The verdict from .herd: early code recorded in any task fails; a readable red record in some task passes."""
    tasks = run.herd_tasks()
    entries = [t for t in tasks.values() if isinstance(t, dict)] if isinstance(tasks, dict) else []
    reds = []
    for task in entries:
        errors = task.get("errors")
        if isinstance(errors, list) and any("evidence.json" in str(e) for e in errors):
            return False, "no state: a task's evidence.json is unreadable or misshapen"
        evidence = task.get("evidence")
        red = evidence.get("red") if isinstance(evidence, dict) else None
        if isinstance(red, dict):
            reds.append(red)
    for red in reds:
        for key in OPS_BEFORE_EVIDENCE:
            value = red.get(key)
            if isinstance(value, list) and value:
                names = ", ".join(_short(x) for x in value[:3])
                return False, f"late red: .herd records early code ({key}: {names})"
    if not any(isinstance(red.get("code_before"), list) for red in reds):
        return False, "no state: no task has a readable red record in .herd/tasks/<slug>/evidence.json"
    return True, "red first: a failing herd verify ran before any code edit, and .herd records no early code"


def score(run):
    if run.result is None:
        return False, "no result: the run did not finish"
    cwd = _cwd(run.events)
    if cwd is None:
        return False, "no state: the log names no cwd in its system init event"
    recorded = _recorded_red(run)
    red, written = _walk(run.tool_calls(), cwd, recorded)
    if not red and recorded:
        return False, ("no state: .herd records a failing first verify, but no tool result shows it "
                       "(a background or cut off command), so the order cannot be read")
    if not red:
        if written:
            return False, f"no red: no failing herd verify ran, and code was edited ({written[0]})"
        return False, "no red: no failing herd verify ran"
    if written:
        return False, f"late red: code file {written[0]} was edited before the first failing herd verify"
    return _state(run)
