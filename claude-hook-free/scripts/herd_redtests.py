"""A test the task wrote before its red run, and changed after it: may the change stand? (0.24.18)

`herd done` refuses a weakened test, and a wrong test that the builder corrects looks the same as one it bent to fit
its code. What tells them apart is why the original test fails on the finished work, so Herd runs it there:

- it passes: there was nothing to correct, refused;
- Herd cannot run it: refused, as before;
- it fails: a separate subagent on the design model (herd:herd-judge) reads the request, both versions and the failure,
  and says what is wrong: `test-wrong`, `code-wrong`, or `too-loose` (the test was wrong, the new one checks too
  little). The SubagentStop hook reads the verdict from the judge's own log, so the builder never writes it.

Tests that existed at `herd init` never go to the judge. For them, and before any judge, a `test-change` note may
explain the change: `unexplained` reads it. herd.py passes itself as `h` (it imports this module lazily).
"""
import ast
import hashlib
import json
import re
import shlex
import tempfile
import textwrap
from collections import Counter
from difflib import unified_diff
from pathlib import Path
import xml.etree.ElementTree as ET

JUDGE = "herd:herd-judge"
RECORD = "judged-tests.json"  # {"files": {path: what the original does}, "verdicts": [...]}, a guarded state file
OUTSIDE = "(outside a test)"  # check lines of a helper, a class or the module
VERDICTS = ("test-wrong", "code-wrong", "too-loose")
VERDICT_LINE = re.compile(r"^[\s*`>-]*VERDICT:?\s+(.+?)::(.+?)\s+(" + "|".join(VERDICTS) + r")\b[`*]*\s*[:.,-]?\s*(.*)$", re.M)
MIN_REASON = 5  # words
CLIP = 300
NO_FRAMEWORK = 75

# runs one unittest-style file by its path and writes [[name, outcome, traceback], ...] to argv[2]
UNITTEST = """\
import importlib.util as u, json, sys, traceback, unittest
try:
    import tests
except ImportError:
    pass
rows = []
def save(code=0):
    with open(sys.argv[2], "w") as f:
        json.dump(rows, f)
    sys.exit(code)
class R(unittest.TestResult):
    def add(self, t, how, why=""):
        case = getattr(t, "test_case", t)
        rows.append([type(case).__qualname__ + "." + getattr(case, "_testMethodName", str(case)), how, why])
    def addSuccess(self, t): self.add(t, "passed")
    def addSkip(self, t, why): self.add(t, "skipped", why)
    def addError(self, t, e): self.add(t, "failed", "".join(traceback.format_exception(*e)))
    def addFailure(self, t, e): self.add(t, "failed", "".join(traceback.format_exception(*e)))
    def addSubTest(self, t, sub, e):
        if e is not None:
            self.add(sub, "failed", "".join(traceback.format_exception(*e)))
    def addExpectedFailure(self, t, e): self.add(t, "skipped", "expected failure")
    def addUnexpectedSuccess(self, t): self.add(t, "failed", "unexpected success")
spec = u.spec_from_file_location("added_test", sys.argv[1])
mod = u.module_from_spec(spec)
try:
    spec.loader.exec_module(mod)
except ModuleNotFoundError as e:
    if e.name == "pytest":
        sys.exit(75)
    rows.append(["", "failed", traceback.format_exc()])
    save()
except BaseException:
    rows.append(["", "failed", traceback.format_exc()])
    save()
unittest.TestLoader().loadTestsFromModule(mod).run(R())
save()
"""


def sha(text):
    return hashlib.sha1((text or "").encode("utf-8", "replace")).hexdigest()


def current(root, f):
    try:
        return (Path(root) / f).read_text(errors="replace")
    except OSError:
        return ""  # deleted


# ---- which tests changed ----------------------------------------------------

def _functions(text):
    """{qualified name: source} of a Python file's test functions, decorators included; None when it does not parse."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return None
    lines, out = text.splitlines(), {}

    def walk(nodes, prefix):
        for n in nodes:
            if isinstance(n, ast.ClassDef):
                walk(n.body, prefix + n.name + ".")
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
                first = min([n.lineno] + [d.lineno for d in n.decorator_list])
                out[prefix + n.name] = textwrap.dedent("\n".join(lines[first - 1:n.end_lineno]))
    walk(tree.body, "")
    return out


def _counts(h, source):
    return h._code_lines("x.py", (source or "").splitlines())


def _skips(h, source):
    return h.skip_lines("x.py", (source or "").splitlines())


def changed_tests(h, old, new):
    """The names of the original tests that lost or changed a check line, or got a skip. OUTSIDE stands for lines
    that no test function holds, and for a file that does not parse."""
    before, after = _functions(old), _functions(new)
    if before is None or after is None:
        return [OUTSIDE]
    whole, now = _counts(h, old), _counts(h, new)
    gone = Counter({x: n - now[x] for x, n in whole.items() if n > now[x] and h.TEST_LINE.search(x)})
    names, held = [], Counter()
    for name, source in before.items():
        was, has = _counts(h, source), _counts(h, after.get(name))
        lost = Counter({x: n - has[x] for x, n in was.items() if gone[x] and n > has[x]})
        held += lost
        if lost or _skips(h, after.get(name)) - _skips(h, source):
            names.append(name)
    skips = sum((_skips(h, new) - _skips(h, old)).values())
    in_tests = sum(sum((_skips(h, after.get(t)) - _skips(h, before[t])).values()) for t in names)
    if any(n > held[x] for x, n in gone.items()) or skips > in_tests:
        names.append(OUTSIDE)
    return names


# ---- the note that explains a changed test ----------------------------------------

MIN_QUOTE = 4  # words of the request in a row; all of them when it has fewer
MIN_OWN = 4  # words of its own, COMMON ones and FILLER left out
FILLER = {"request", "says", "said", "asks", "asked", "because", "change", "changed", "now"}
# words that say nothing about what a test checks
COMMON = set("""a all also and any are assert be been but by can def do does for from get had has have if in into is it its
    must no none not of on one or our out pytest return self should still so than that the their them then there these
    they this to true false unittest use used was were what when which while will with would you your""".split())


def _words(text):
    """The words and numbers of a text or of code, names split (`test_empty_file`, `emptyFile`), COMMON ones out."""
    found = re.findall(r"[a-z]+|\d+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).lower())
    return {w.rstrip("s") for w in found if (w.isdigit() or len(w) > 2) and w not in COMMON
            and not w.startswith(("assert", "test"))}


def _about(h, name, old, new):
    """The words of what a changed test checks: the original test, and the values its new check lines hold. For
    OUTSIDE, the changed lines."""
    before, after = _functions(old) or {}, _functions(new) or {}
    if name in before:
        was, now = before[name], after.get(name, "")
        fresh = [x for x in _counts(h, now) - _counts(h, was) if h.TEST_LINE.search(x) and not x.startswith("def ")]
        return _words(was + "\n" + "\n".join(x.split("#", 1)[0] for x in fresh))
    was, now = Counter(x.strip() for x in old.splitlines()), Counter(x.strip() for x in new.splitlines())
    return _words("\n".join([*(was - now), *(x.split("#", 1)[0] for x in now - was)]))


def _parts(h, text, request):
    """(quotes, rest) of a note: its runs of MIN_QUOTE or more words in a row that the request holds, and its other words."""
    # brackets around words of the note go, those of code stay: `(it is high)`, but `f(1)`
    said = re.sub(r"(?<!\S)[(\[{]+|(?<!\S)([^\s(\[{]+?)[)\]}]+(?!\S)", r"\1", h._squash(text, markers=False))
    words = [w for w in (x.strip(":,;.") for x in said.split()) if re.search(r"\w", w)]
    source, quotes, rest, i = h._squash(request or ""), [], [], 0
    least = max(1, min(MIN_QUOTE, len(source.split())))
    while i < len(words):
        j = i + least
        if j > len(words) or not h._holds(source, " ".join(words[i:j])):
            rest += [words[i]] if words[i] not in COMMON | FILLER else []
            i += 1
            continue
        while j < len(words) and h._holds(source, " ".join(words[i:j + 1])):
            j += 1
        quotes.append(" ".join(words[i:j]))
        i = j
    return quotes, rest


def note_fault(h, text, tests, request):
    """Why a note's text (its file left out) does not explain the changed tests ({name: its words}), or None. It names
    each one, quotes the request (when one is recorded) in words that touch what that test checks, and says something
    of its own. A run that fixed the wrong place quoted only the task's title for a test about something else (0.24.19
    baseline, adv-pytest-no-tests-ran)."""
    short = {name: name.rsplit(".", 1)[-1] for name in tests if name != OUTSIDE}
    missing = [n for n in short.values() if not re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)]
    if missing:
        return f"does not name {', '.join(missing)}"
    for n in sorted(short.values(), key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(n)}(?!\w)", " ", text)
    quotes, rest = _parts(h, text, request)
    if request is not None and not quotes:
        return f"quotes no {MIN_QUOTE} words in a row of the request"
    if len(rest) < MIN_OWN:
        return "only repeats the request: say what the test checked and why those words make that wrong"
    if request is not None:
        said = _words(" ".join(quotes))
        for name, about in tests.items():
            if not said & about:
                what = f"`{short[name]}`" if name in short else "the changed lines"
                return (f"quotes words of the request that name nothing {what} checks, so they do not ask to change it: "
                        "read the request again, the fix may belong somewhere else")
    return None


def unexplained(h, f, old, new, notes, request):
    """None when the `test-change` notes explain every changed test of f, else what a note must say, and why the last
    one for f does not."""
    names = [OUTSIDE] if not new.strip() else changed_tests(h, old, new) or [OUTSIDE]
    tests = {n: _about(h, n, old, new) for n in names}
    mine = [str(n.get("text", ""))[len(f):].lstrip(":") for n in notes if re.match(re.escape(f) + r"\s*:", str(n.get("text", "")))]
    left = {n: a for n, a in tests.items() if all(note_fault(h, t, {n: a}, request) for t in mine)}
    if not left:
        return None
    named = ", ".join(n.rsplit(".", 1)[-1] for n in left if n != OUTSIDE)
    target = f"{f}::{named}" if named else f
    words = "the request says '<its words>', so " if request is not None else ""
    return (f"explain it with `herd note --test-change \"{target}: {words}<what the test checked, and why that is now "
            "wrong>\"`" + (f" (the last note {note_fault(h, mine[-1], left, request)})" if mine else ""))


# ---- what the original does on the finished work ------------------------------

def why(trace, f):
    """The last exception of a native traceback, and the place in the test file it came through."""
    lines = [x for x in trace.splitlines() if x.strip()]
    frames = [i for i, x in enumerate(lines) if re.match(r'\s*File "', x)]
    said = [x for x in lines[frames[-1] + 1 if frames else 0:] if not x.startswith((" ", "\t"))] or lines[-1:]
    own = [re.search(r"line (\d+)", lines[i]) for i in frames if Path(f).name in lines[i]]
    place = f" (at {f}:{own[-1][1]})" if own and own[-1] else ""
    return " ".join(" ".join(said).split())[:CLIP] + place


def _junit_rows(path, f):
    """[[name, outcome, traceback]] of a pytest report: names without the module or the [parameters]."""
    stem, rows = Path(f).stem, []
    for case in ET.parse(path).getroot().iter("testcase"):
        parts = [p for p in (case.get("classname") or "").split(".") if p]
        parts = parts[len(parts) - parts[::-1].index(stem):] if stem in parts else parts
        bad = [x for x in case if x.tag in ("failure", "error")]
        if not case.get("classname"):  # a file that did not load
            name = ""
        else:
            name = ".".join(parts + [case.get("name", "").split("[", 1)[0]])
        how = "failed" if bad else "skipped" if case.find("skipped") is not None else "passed"
        rows.append([name, how, (bad[0].text or bad[0].get("message") or "") if bad else ""])
    return rows


def run_original(h, root, f, text):
    """(rows, None) of the original file run in a copy of the finished work, or (None, why Herd cannot run it)."""
    if not f.endswith(".py"):
        return None, "Herd runs single test files only for Python"
    cmd, problem = h._added_test_command(root)
    if problem:
        return None, problem
    pytest = cmd is not None and any(Path(w).name == "pytest" for w in h._command_words(cmd))
    with tempfile.TemporaryDirectory(prefix="herd-judge-") as tmp:
        work, out = Path(tmp) / "work", Path(tmp) / "report"
        env = h.copy_of_work(root, work)
        target = work / f
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            target.unlink()
        target.write_text(text)
        if pytest:
            line = f"{cmd} -p no:cacheprovider --tb=native --junitxml={shlex.quote(str(out))} {shlex.quote(f)}"
            module = f"{shlex.quote(h.project_python(root))} -m {line}" if cmd.split()[0] == "pytest" else None
        else:
            line = shlex.join([h.project_python(root), "-B", "-c", UNITTEST, f, str(out)])
        code, said = h.run_check(work, line, h.ADDED_TEST_TIMEOUT, env=env)
        if pytest and module and code == 127:  # no `pytest` command, as in a checkout of pytest itself: try the module
            code, said = h.run_check(work, module, h.ADDED_TEST_TIMEOUT, env=env)
        if code is None:
            return None, f"it timed out after {h.ADDED_TEST_TIMEOUT} s"
        try:
            rows = _junit_rows(out, f) if pytest else json.loads(out.read_text())
        except (OSError, ValueError, ET.ParseError):
            return None, ("it needs pytest, which is not installed" if code == NO_FRAMEWORK and not pytest else
                          f"the runner wrote no result (exit {code}): " + " ".join(said.split())[-160:])
        rows = [[n, how, trace.replace(f"{work}/", "")] for n, how, trace in rows]  # the copy is gone after this
    return (rows, None) if rows else (None, "no test in it ran")


def outcomes(h, root, f, old, new):
    """{test name: {"outcome": "failed" | "passed" | "unknown", "why"}} for each changed test of the original file."""
    rows, fault = run_original(h, root, f, old)
    out = {}
    for name in changed_tests(h, old, new):
        if rows is None:
            out[name] = {"outcome": "unknown", "why": fault}
            continue
        mine = [r for r in rows if r[0] == "" or name in (r[0], OUTSIDE)]
        bad = next((r for r in mine if r[1] == "failed"), None)
        if bad:
            out[name] = {"outcome": "failed", "why": why(bad[2], f)}
        elif any(r[1] == "passed" for r in mine):
            out[name] = {"outcome": "passed", "why": ""}
        else:
            out[name] = {"outcome": "unknown", "why": "the original did not run (skipped or not collected)"}
    return out


# ---- the record, the brief and the verdict -------------------------------------

def _record(h, root, slug):
    rec = h._state(Path(h._dir(root, slug)) / RECORD, {})
    rec = rec if isinstance(rec, dict) else {}
    return {"files": rec.get("files") if isinstance(rec.get("files"), dict) else {},
            "verdicts": [v for v in rec.get("verdicts") or [] if isinstance(v, dict)]}


def _save(h, root, slug, rec):
    (Path(h._dir(root, slug)) / RECORD).write_text(json.dumps(rec, indent=2) + "\n")


def can_judge(h, root, slug):
    """Whether this session can spawn a judge whose model and words Herd reads: Claude Code with the hooks."""
    return h.task_models(root, slug) is not None and not h._same_session(
        h._state(Path(h._dir(root, slug)) / "start.json", {}))


def brief(h, root, slug):
    """`herd judge-brief`: run the originals on the finished work, record what they do, and return the judge's text."""
    d = Path(h._dir(root, slug))
    red = h._state(d / "red-tests.json", {})
    red = red if isinstance(red, dict) else {}
    weak = [f for f in h.weakened_tests(root, h._state(d / "start.json", {}), red) if isinstance(red.get(f), str)]
    if not weak:
        return "nothing to judge: no test file written before the red run lost or changed a check since"
    rec, parts, ask = _record(h, root, slug), [], []
    for f in sorted(weak):
        old, new = red[f], current(root, f)
        tests = outcomes(h, root, f, old, new)
        rec["files"][f] = {"old": sha(old), "new": sha(new), "at": h.now(), "tests": tests}
        parts += [f"## {f}", ""]
        for name, t in tests.items():
            said = {"failed": f"fails on the finished work: {t['why']}", "passed": "still passes on the finished work: "
                    "nothing to correct, the change is refused", "unknown": f"cannot be judged: {t['why']}"}
            parts.append(f"- original `{name}` {said[t['outcome']]}")
            ask += [f"{f}::{name}"] if t["outcome"] == "failed" else []
        parts += ["", "```diff", *unified_diff(old.splitlines(), new.splitlines(), "original (before the red run)",
                                              "now", lineterm="", n=8), "```", ""]
    _save(h, root, slug, rec)
    head = ["# Is the test wrong, or the code?", "", "The request, word for word, is in " + str(d / "request.md") + ".", ""]
    if ask:
        head += ["Give one verdict for each of: " + ", ".join(ask), ""]
    return "\n".join(head + parts).rstrip()


def final_text(log, hook):
    """What a subagent ended with: the last of its text blocks and SubagentHandback messages (spike S3)."""
    last = None
    try:
        raw = Path(log).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, TypeError, ValueError):
        raw = []
    for line in raw:
        try:
            d = json.loads(line)
            blocks = d["message"]["content"] if d["type"] == "assistant" else []
        except (ValueError, KeyError, TypeError, RecursionError):
            continue
        for b in [{"type": "text", "text": blocks}] if isinstance(blocks, str) else blocks:
            if not isinstance(b, dict):
                continue
            inp = b.get("input") if b.get("name") == "SubagentHandback" else None
            text = b.get("text") if b.get("type") == "text" else inp.get("message") if isinstance(inp, dict) else None
            last = text if isinstance(text, str) and text.strip() else last
    said = hook.get("last_assistant_message")
    return last or (said if isinstance(said, str) else "")


def record_verdicts(h, root, slug, model, matches, text):
    """Keep the verdicts of a judge that ran on the design model, each tied to both versions of its file."""
    if not matches:
        return
    rec, new = _record(h, root, slug), []
    for f, name, verdict, reason in VERDICT_LINE.findall(text):
        f, name = f.strip(" `*"), name.strip(" `*")
        at = rec["files"].get(f) or {}
        test = (at.get("tests") or {}).get(name)
        if not test or test.get("outcome") != "failed" or sha(current(root, f)) != at.get("new"):
            continue
        if len(reason.split()) < MIN_REASON:
            continue
        new.append({"file": f, "test": name, "old": at["old"], "new": at["new"], "verdict": verdict,
                    "reason": reason.strip()[:CLIP], "failed": test["why"], "model": model, "at": h.now()})
    if not new:
        return
    rec["verdicts"] += new
    _save(h, root, slug, rec)
    for v in new:
        h.add_note(root, slug, "decision", f"changed test {v['file']}::{v['test']}: {v['verdict']}, says the herd-judge "
                   f"({v['model']}): {v['reason'].rstrip('.')}. The original failed with: {v['failed']}")


def judged(h, root, slug, f, old):
    """None when the changes to f, a test file written before the red run, may stand; else what to do about them."""
    if not can_judge(h, root, slug):
        return ""
    new = current(root, f)
    rec = _record(h, root, slug)
    model = h.task_models(root, slug)["design"]
    spawn = (f"spawn {JUDGE} with model {model} (`run_in_background: false`) with the project folder and the full "
             "`herd` command (no subcommand), then run `herd done` again")
    mine = [v for v in rec["verdicts"] if v.get("file") == f and v.get("old") == sha(old)]
    names = changed_tests(h, old, new)
    for v in mine:  # a judge that blamed the code is not asked again about the same original
        if v.get("verdict") == "code-wrong" and v.get("test") in names:
            return (f"the herd-judge says the code is wrong, not `{v['test']}`: {v.get('reason')}. Restore that test and "
                    "fix the code")
    at = rec["files"].get(f) or {}
    if at.get("old") != sha(old) or at.get("new") != sha(new):
        return f"If the original test was itself wrong, {spawn}"
    tests = at.get("tests") or {}
    for name in names:
        t = tests.get(name) or {}
        if t.get("outcome") == "passed":
            return f"The original `{name}` still passes on this work, so there was nothing to correct: restore it"
        if t.get("outcome") != "failed":
            return f"Herd cannot tell why the original `{name}` would fail ({t.get('why') or 'no result'}): restore it"
        got = [v for v in mine if v.get("test") == name and v.get("new") == sha(new)]
        if not got:
            return f"No verdict yet on `{name}`: {spawn}"
        if got[-1].get("verdict") != "test-wrong":
            return (f"the herd-judge says the new `{name}` checks too little: {got[-1].get('reason')}. Correct only the "
                    f"mistake, then {spawn}")
    return None
