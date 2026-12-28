#!/usr/bin/env python3
"""herd: the evidence harness. Standard library only, Python 3.11+.

A task is `.herd/tasks/<slug>/task.toml`: a goal plus success criteria, each with a
`check` command. `herd verify` runs the checks and stores evidence. `herd done` refuses to finish without
fresh, passing evidence and the run rules: red first, the standard attacks and frozen human criteria.
"""
import sys

HOOK_VERBS = ("lint", "preinit", "guard", "design-hook", "stop-record")  # run by Claude Code or Codex: never break it
if sys.version_info < (3, 11):  # keep this block parseable by old Pythons: it runs before tomllib is imported
    if sys.argv[1:2] and sys.argv[1] in HOOK_VERBS:
        sys.exit(0)  # a hook must never break the session; the CLI says why below
    sys.exit("herd needs Python 3.11 or newer, found " + sys.version.split()[0])
if sys.argv[1:2] == ["preinit"]:  # the PreToolUse hook runs before every Bash command: leave before the imports
    PREINIT_RAW = sys.stdin.read() if not sys.stdin.isatty() else ""
    if "herd.py" not in PREINIT_RAW or all(w not in PREINIT_RAW for w in ("init", "status", "reopen")):
        sys.exit(0)


def _patch_targets(patch):
    """Paths in an apply_patch tool input, including both ends of a move."""
    import re
    return re.findall(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", patch, re.M)


def _active_root(hook):
    """The nearest folder, above the hook's cwd, CLAUDE_PROJECT_DIR, the edited file or a `cd` target, that has an
    active task (`.herd/active`), or None. The session's cwd moves with `cd`, and a nested git repository has no
    `.herd`, so the cwd alone can miss the task. Standard library only, before the imports: the guard's fast path."""
    import os
    import re
    hook = hook if isinstance(hook, dict) else {}
    inp = hook.get("tool_input") if isinstance(hook.get("tool_input"), dict) else {}
    cwd = hook.get("cwd") if isinstance(hook.get("cwd"), str) and hook.get("cwd") else os.getcwd()
    starts = [cwd, os.environ.get("CLAUDE_PROJECT_DIR") or ""]
    starts += [os.path.dirname(os.path.join(cwd, inp[k])) for k in ("file_path", "notebook_path")
               if isinstance(inp.get(k), str) and inp[k]]
    if hook.get("tool_name") == "apply_patch" and isinstance(inp.get("command"), str):
        starts += [os.path.dirname(os.path.join(cwd, path)) for path in _patch_targets(inp["command"])]
    elif isinstance(inp.get("command"), str):
        starts += [os.path.join(cwd, os.path.expanduser(m.strip("'\""))) for m in re.findall(
            r"\b(?:cd|pushd|git\s+-C)\s+(?:--\s+)?([^\s;&|)]+)", inp["command"])]
    for start in filter(None, starts):
        d = os.path.realpath(start)
        while not os.path.isfile(os.path.join(d, ".herd", "active")):
            try:  # a git worktree has its own tasks: never reach the checkout that holds it
                with open(os.path.join(d, ".git")) as f:
                    if "/worktrees/" in f.read(500):
                        break
            except OSError:
                pass
            if os.path.dirname(d) == d:
                break
            d = os.path.dirname(d)
        else:
            return d
    return None


BASH_WRITE_HINTS = (">", "sed", "tee", "mv", "cp", "rm", "touch", "truncate", "install", "rsync", "ln", "dd",
                    "chmod", "chown", "chgrp", "patch", "apply", "python", "pypy", "node", "ruby", "perl", "deno", "bun")


def _run_session(hook):
    """Whether an edit tool's or Bash command's session log mentions /herd:run: then the guard checks that `herd init`
    ran first (init_first). Standard library only, before the imports: the guard's fast path with no active task."""
    import os
    hook = hook if isinstance(hook, dict) else {}
    log = hook.get("transcript_path")
    if hook.get("tool_name") not in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Bash") or not isinstance(log, str) or not log:
        return False
    cmd = (hook.get("tool_input") or {}).get("command") if isinstance(hook.get("tool_input"), dict) else None
    if hook.get("tool_name") == "Bash" and not (isinstance(cmd, str) and any(t in cmd for t in BASH_WRITE_HINTS)):
        return False  # a command that cannot write (ls, grep, git diff) needs no log read
    try:
        with open(log, "rb") as f:
            return os.environ.get("HERD_HOST") != "codex" and b"herd:run" in f.read()
    except (OSError, ValueError):
        return False


if sys.argv[1:2] == ["guard"]:  # the PreToolUse guard runs before every Bash command and edit: with no active
    import json  # task, leave before the other imports
    GUARD_RAW = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        _hook = json.loads(GUARD_RAW)
    except Exception:  # noqa: BLE001 - bad input (even nested too deep): the CLI path below reports it
        _hook = {}
    try:
        _found = _active_root(_hook)
    except Exception:  # noqa: BLE001 - a deleted cwd and the like: the CLI path below reports it in one line
        _found = ""
    if _found is None and not _run_session(_hook):
        sys.exit(0)

import contextlib
import fnmatch
import glob
import hashlib
import itertools
import json
import os
import re
import shlex
import shutil
import tempfile
import subprocess
import time
import tokenize
import tomllib
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # ponytail: Windows has no flock; parallel inits there can still race
    fcntl = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import herd_detect
import herd_preflight
import herd_redtests
import herd_regression
import herd_review
import herd_review_hosts
import herd_triage

SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
SOURCES = ("human", "agent-proposed")
TAIL_CHARS = 2000
DEFAULT_TIMEOUT = 300

TEMPLATE = '''goal = {goal}

# One [[criteria]] block per success criterion. `check` is a shell command; exit 0 means pass.
# source = "human" for criteria the human wrote, "agent-proposed" for ones you added.
# An empty check is allowed: the criterion is then `unchecked` and never counts as met.
# For a `human` criterion add `coverage = "what the check proves and what it does not"`.
# Top level: test_budget = "what is and is not tested", known_limits = "when the claim may fail",
# and one [[inputs]] table per input (inputs = [] if none):
#
# [[inputs]]
# human = "the input as the human described it"
# program = "the input as the program receives it"
#
# [[criteria]]
# id = "C1"
# text = "Given ..., when ..., then ..."
# source = "agent-proposed"
# check = "python3 -m unittest"
'''


QUICK = '''route = "quick"
goal = {goal}

[[criteria]]
id = "C1"
text = {goal}
source = "agent-proposed"
check = {check}
'''

# the fix route: the quick template, with the two fields the standard route has (issue #288)
FIX = QUICK.replace('route = "quick"\n', 'route = "fix"\ntest_budget = ""\nknown_limits = ""\n')
# the docs route (issue #227): the quick template; more criteria may be added, and only docs files may change
DOCS = QUICK.replace('route = "quick"\n', 'route = "docs"\n')
LIGHT_ROUTES = ("quick", "docs")  # no design step, no attacks, no inputs; red first stays
# docs route: the files a docs task may change. Agent instructions and anything under a dot-folder are behaviour.
PROSE_EXT = (".md", ".markdown", ".rst", ".adoc")
DOCS_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")
AGENT_FILES = {"skill.md", "claude.md", "agents.md", "gemini.md"}

VACUOUS = re.compile(r"(true|:|exit( \d+)?|(?:echo|printf)\b.*|test -[fe] \S+)")  # one command of a chain
CHAIN = ("&&", "||", ";", "|", "&", "\n")


def vacuous(cmd):
    """True when cmd runs no project code: each command of its chain is `true`, `:`, `exit N`, echo, printf or
    `test -f/-e PATH`, and none substitutes one (`$(...)`, backticks; a single-quoted one is text)."""
    cmd = cmd.strip()
    if re.search(r"\$\(|`", re.sub(r"'[^']*'", "", cmd)):
        return False
    lex = shlex.shlex(cmd, posix=False, punctuation_chars=True)  # keeps quotes, so a quoted `;` is not a chain
    lex.whitespace = " \t\r"  # a newline separates commands
    try:
        parts, cur = [], []
        for t in lex:
            if t in CHAIN:
                parts.append(cur)
                cur = []
            else:
                cur.append(t)
    except ValueError:  # unbalanced quotes
        return bool(VACUOUS.fullmatch(cmd))
    parts = [p for p in parts + [cur] if p]
    return bool(parts) and all(VACUOUS.fullmatch(" ".join(p)) for p in parts)  # ponytail: `\$(` escaped is not seen


PER_FILE_LINT = {
    "python": ('ruff check {file}', '["**/*.py"]'),
    "node": ('npx eslint {file}', '["**/*.js", "**/*.jsx", "**/*.ts", "**/*.tsx"]'),
}
LINT_TIMEOUT = 20
QUANT = re.compile(r"\b(any|every|whatever|whichever|many|each|arbitrary)\b", re.I)
SCALE = re.compile(r"\b(big|large|huge|massive|thousands|millions|scale|scalable)\b", re.I)
VARIES = re.compile(r"\b(vary|varies|varied|varying|variation|generated?|random\w*|seeds?|property|fuzz\w*|"
                    r"parametri[sz]ed|families|several|multiple|across|sizes?)\b", re.I)
SCALED = re.compile(r"\b(scales?|sizes?|largest?|big|biggest|huge|time limit|timed|timing|seconds|performance|"
                    r"runtime|latency|up to \d+)\b", re.I)
# "review" is never written since 0.13.0; it stays so the notes of a 0.12.x task are still counted and shown
NOTE_KINDS = ("found", "fixed", "open", "tried", "decision", "late-red", "review", "human-change", "guard",
              "owned-changed", "test-change")
# red first: files that do not count as code written before the first verify
DOC_EXT = (".md", ".rst", ".txt",  # docs, and setup and config files
           ".toml", ".json", ".yaml", ".yml", ".cfg", ".ini", ".lock")
TEST_DIRS = {"test", "tests", "spec", "specs", "__tests__", "testdata", "fixtures"}
TEST_FILE = re.compile(r"^test_.*|.*_test\.[^.]+$|.*\.(test|spec)\.[^.]+$|.*_spec\.[^.]+$|^conftest\.py$")
LEVELS = ("low", "medium", "high")
ESCALATE_AFTER = 3  # consecutive failing verifies of one criterion before the agent must ask the human
# the standard attacks of the adversarial pass (skills/run/adversarial.md): `herd done` needs a passing command or an n/a for each
ATTACKS = {"bad-input": "bad input at every entry point ends in a clear message, never a traceback",
           "collision": "two distinct entries that share a name, value or position both count, while input that "
                        "contradicts itself (one identity given twice with different data) is refused, unless the "
                        "request says which one wins",
           "one-bad-part": "an entry is skipped only when that cannot change a requested answer, while a broken requested "
                           "one fails clearly; a warning with exit 0 is not a refusal",
           "recount": "every reported number recomputed from the output with separate code, on the generated and "
                      "collision inputs too",
           "refusal": "every kind of input the program refuses (cannot be reached, not found, invalid) is confirmed "
                      "refusable by separate, simpler code on generated inputs, so nothing it could serve is refused",
           "other-reading": "each input, generated in every way a person could read the human's words for it, by code "
                            "that calls no project code, is served without the caller choosing or preparing anything"}
REFUSAL_FIRST = ("no refusal attack yet: before building, list what the program will refuse (cannot be reached, "
                 "not found, invalid) and log `herd note --tried --attack refusal --check \"<command>\"` with "
                 "separate code; it should fail now")
OTHER_READING_FIRST = ("no other-reading attack yet: before building, name at least two readings of the human's words "
                       "for each input and log `herd note --tried --attack other-reading --check \"<command>\"` with "
                       "code that calls no project code; it should fail now")
def _first(name, what):
    return (f"no {name} attack yet: before building, {what} and log `herd note --tried --attack {name} --check "
            "\"<command>\"`; it should fail now (`n/a:` with the reason when it cannot apply)")


# every standard attack is logged before building, so that it shapes the design: the first verify refuses otherwise
FIRST_VERIFY_ATTACKS = (
    ("bad-input", _first("bad-input", "list every entry point")),
    ("collision", _first("collision", "decide what counts twice and what contradicts itself")),
    ("one-bad-part", _first("one-bad-part", "decide which broken entries can change a requested answer")),
    ("recount", _first("recount", "list every number the program will report")),
    ("refusal", REFUSAL_FIRST), ("other-reading", OTHER_READING_FIRST))
# the attacks that may reuse a criterion's check (--covered-by) instead of their own command: those whose job a
# criterion test can already do, comparing the program with separate code
COVERABLE = ("recount", "refusal", "other-reading")
# flags with a command that runs the program itself, and the attacks each goes with
PROGRAM_FLAGS = {"refuses": ("bad-input", "collision", "one-bad-part"), "example": ("other-reading",)}
# the other-reading note fields the owned freeze compares (a change names its flag); `at` and `elapsed_s` never count
OWNED_NOTE_FIELDS = (("text", "--text"), ("check", "--check"), ("covered_by", "--covered-by"), ("example", "--example"),
                     ("cases", "--cases"), ("expect", "--expect"), ("timeout_s", "--timeout"))
CASE_LINE_CHARS, CASE_TAIL_LINES = 120, 20  # a case's expected and actual line in a fault; its tail, per part
OWNED_SKIP_SUFFIX = (".md", ".rst", ".txt")  # the reach check (G4) reads no prose
# at medium and high risk the attacks that need one, unless n/a
REQUIRED_PROGRAMS = (("collision", "refuses", "input that contradicts itself, which the program must refuse; "
                      "`--refuses \"n/a: <reason>\"` when none can, or the request says which entry wins"),
                     ("one-bad-part", "refuses", "a broken requested entry, which the program must refuse: the "
                      "command runs the program on that entry and exits 1 to 125 with a message, for example "
                      "`python3 -c \"import app; app.parse('bad')\"`; a hook or guard is called through its Python "
                      "function or with its JSON input on stdin"),
                     ("other-reading", "example", "the input written as the human described it"))
EXPECT_HINT = ('--expect "<text>": the output of a tiny case you solve by hand, never the program\'s own output')
RANDOM = re.compile(r"\b(random\w*|seed(s|ed)?|fuzz\w*|property[- ]based|property tests?|hypothesis)\b", re.I)
UNIVERSAL = re.compile(r"\b(any|every|all|whatever|whichever|arbitrary)\b", re.I)  # a human claim over all inputs
# ponytail: a word list, so it misses limits worded otherwise and flags some harmless ones; it never blocks
NARROWS = re.compile(r"\b(only|first|rejected|rejects?|refused|refuses?|cannot|can't|unsupported|not supported|"
                     r"not handled|assumes?|assumed|ignored|ignores?|limited to|skipped|skips?|dropped|drops?|"
                     r"excluded|excludes?|omitted|omits?|unreachable|not reached)\b", re.I)
MAX_NARROWED = 5


def narrowing(criteria, known_limits):
    """(human any/every claims as 'C1 says "any"', known-limit sentences that narrow them). Open notes are left
    out: the report already lists them under Not proven."""
    claims = [f"{c.get('id', '?')} says '{m.group(0)}'" for c in criteria
              if c.get("source") == "human" and (m := UNIVERSAL.search(str(c.get("text", ""))))]
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", str(known_limits or ""))  # not at ';', 'e.g.' or decimals
    hits = list(dict.fromkeys(s.strip() for s in sentences if s.strip() and NARROWS.search(s)))
    return (claims, hits) if claims else ([], [])


def narrowed_claims(ev):
    """One line per known limit that narrows a human any/every claim: shown as not proven, for the human."""
    claims, hits = narrowing(ev.get("results", []), ev.get("known_limits"))
    out = [f"{', '.join(claims)}; narrowed by: {s}" for s in hits[:MAX_NARROWED]]
    return out + ([f"and {len(hits) - MAX_NARROWED} more narrowing limits in known_limits"]
                  if len(hits) > MAX_NARROWED else [])
MAX_TEXT_WORDS, MAX_COVERAGE_WORDS = 40, 50  # advisory limits, see length_warnings
SLOW_S = 60  # `herd verify` names a check that took longer. Evidence only: it never fails anything
WORKTREES = ".claude/worktrees"  # where `herd init --worktree` puts tasks; Claude Code's EnterWorktree can enter it
OWN_FILES = (".", ":!.herd")  # pathspec: this checkout's work, not Herd's own state
# Test runners' own words for an empty run, and for a run that executed tests. Advisory, so the list
# only has to catch the common cases: unittest, pytest, cargo, go, jest, mocha.
ZERO_TESTS = re.compile(r"\bRan 0 tests?\b|\bcollected 0 items\b|\bno tests ran\b|\brunning 0 tests\b"
                        r"|\[no test files\]|\[no tests to run\]|\bNo tests found\b|^[ \t]*0 passing\b", re.M)
SOME_TESTS = re.compile(r"\bRan [1-9]\d* tests?\b|\b[1-9]\d* passed\b|\brunning [1-9]\d* tests?\b"
                        r"|^ok\s+\S+\s+(?:\(cached\)|[\d.]+s)(?!.*\[no tests to run\])"  # go's per-package line
                        r"|^[ \t]*[1-9]\d* passing\b", re.M)


# A run whose every test was skipped proves as little as an empty one (issue #410): unittest's "Ran N" with
# "skipped=N", a pytest summary with skips and nothing passed or failed, jest's "N skipped, N total".
UNITTEST_RAN, UNITTEST_SKIPPED = re.compile(r"\bRan (\d+) tests?\b"), re.compile(r"\bskipped=(\d+)")
PYTEST_SUMMARY = re.compile(r"^=+ (.*\bskipped\b.*) in [\d.]+s\b.*=+$", re.M)
JEST_SKIPPED = re.compile(r"^Tests:\s+(\d+) skipped, (\d+) total\b", re.M)


def ran_only_skipped(output):
    """The output says every test a runner collected was skipped, so none ran."""
    ran = sum(int(n) for n in UNITTEST_RAN.findall(output))
    if ran and sum(int(n) for n in UNITTEST_SKIPPED.findall(output)) >= ran:
        return True
    if any(not re.search(r"\b(passed|failed|xpassed|xfailed|errors?)\b", m) for m in PYTEST_SUMMARY.findall(output)):
        return True
    return any(a == b for a, b in JEST_SKIPPED.findall(output))


def ran_zero_tests(output):
    """The output says a test runner ran no tests, or skipped all it found, and nothing in it says any suite ran
    some."""
    if ran_only_skipped(output):
        return not re.search(r"\b[1-9]\d* passed\b|^[ \t]*[1-9]\d* passing\b", output, re.M)
    return bool(ZERO_TESTS.search(output)) and not SOME_TESTS.search(output)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _secs(a, b):
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return int((datetime.strptime(b, fmt) - datetime.strptime(a, fmt)).total_seconds())


def fmt_duration(secs):
    h, rem = divmod(int(secs), 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s" if m else f"{s}s"


def _dir(root, slug):
    return Path(root) / ".herd" / "tasks" / slug


def active_slug(root):
    p = Path(root) / ".herd" / "active"
    return p.read_text(errors="replace").strip() if p.is_file() else None


@contextlib.contextmanager
def lifecycle_lock(root):
    """Issue #431: init (from its "another task is active" check to its write of .herd/active), cancel, reopen and
    the last step of done take turns in one checkout, so two inits cannot both start a task and a cancel cannot land
    between done's last check and its write. Released when the file closes, also when the process dies."""
    herd = Path(root) / ".herd"
    herd.mkdir(exist_ok=True)
    with open(herd / "lifecycle.lock", "a") as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


# ---- models and design ----------------------------------------------------
# The design steps run on a stronger model than the build, with a "be specific" second look before the attacks
# (issue #102). Models are read from the session logs Claude Code writes, never from what an agent says.

DEFAULT_MODELS = {"design": "sonnet", "build": "haiku"}
FIX_MODELS = {"design": "haiku", "build": "haiku"}  # the fix route (issue #288): explicit herd.toml [models] keys win
FIX_LIMIT = (5, 150)  # code files and added lines; 0.18.1 runs: refactors touch at most 4 files and 115 lines
INIT_BASELINE_S = herd_regression.INIT_BUDGET  # seconds `herd init` waits for a suite it cannot select tests from
ADDED_TEST_TIMEOUT = 120  # seconds for each added or changed test file that `herd done` runs (issue #311)
DESIGNER, BUILDER = "herd:herd-designer", "herd:herd-builder"  # plugin agents: a project's own copy does not count
SESSION_FILE = "herd-session.json"  # in the checkout's git dir: the session log the pre-init hook last saw, and its request
# the exact text measured in the design eval: keep it word for word (the last sentence came after that measurement)
DESIGN_BRIEF = ("Challenge your own understanding of the request and its business context: do not assume you already "
                "know everything. Write ANSWERS.md, saying what you first assumed and what you decided after thinking "
                "it through. Be specific: every success criterion you propose and every input form must state exactly "
                "what the program accepts, what it does with it and what it refuses, so that no choice is left "
                "unstated. Then update your Herd task to match your decisions (the human's criteria stay word for "
                "word), write your attacks and run herd verify."
                " When the request describes output in steps, events, lines, records or state, say in a criterion text, not only in `coverage`, what one of them is, and name every case or input that must produce it.")


HOOK_FREE_MODELS = {"design": "sonnet", "build": "sonnet"}  # the hook-free Claude package: no split


def read_models(root):
    """herd.toml `[models]` over the defaults. A broken file or value is refused: a silent default would run the
    wrong model."""
    path = Path(root) / "herd.toml"
    if not path.exists():
        return dict(DEFAULT_MODELS)
    try:
        cfg = tomllib.loads(path.read_text()).get("models", {})
    except (OSError, ValueError) as e:
        raise ValueError(f"herd.toml: unreadable ({e})") from None
    if not isinstance(cfg, dict):
        raise ValueError("herd.toml: `models` must be a table: [models] design = \"sonnet\", build = \"haiku\"")
    for key, value in cfg.items():
        if key not in DEFAULT_MODELS and key != "review":
            raise ValueError(f"herd.toml: unknown [models] key `{key}`: use design, review or build")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"herd.toml: [models] {key} must be a model name or tier, such as \"sonnet\"")
    return DEFAULT_MODELS | {k: v.strip() for k, v in cfg.items()}


def explicit_models(root):
    """The [models] keys herd.toml sets itself (read_models has checked the file first)."""
    path = Path(root) / "herd.toml"
    cfg = tomllib.loads(path.read_text()).get("models", {}) if path.exists() else {}
    return {k: v.strip() for k, v in cfg.items()}


def task_models(root, slug):
    """The models as herd.toml had them at `herd init`, or None for a task from before 0.14.0."""
    cfg = _state(_dir(root, slug) / "start.json", {}).get("models")
    return cfg if isinstance(cfg, dict) and all(isinstance(cfg.get(k), str) for k in DEFAULT_MODELS) else None


def model_matches(setting, model):
    """A setting is a tier (`sonnet`) or a model name: it matches a model id that contains it."""
    return isinstance(model, str) and setting.strip().lower() in model.lower()


def log_models(path, since=None, until=None, sidechain=False):
    """The models of a session log's assistant lines, in order; a bad line or log gives none. `since` also keeps
    the last line before it (the turn that ran `herd init`). Subagent lines count only with sidechain."""
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, TypeError, ValueError):
        return []
    before, out = [], []
    for line in raw:
        try:
            d = json.loads(line)
            model = d["message"]["model"] if d["type"] == "assistant" else None
            if not model or not isinstance(model, str) or model == "<synthetic>" or (
                    d.get("isSidechain") and not sidechain):
                continue
            at = _when(d.get("timestamp")) if since or until else None
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
        if (since or until) and at is None:
            continue
        if since and at < since:
            before = [model]
        elif not until or at <= until:
            out.append(model)
    return before + out


def _when(stamp):
    try:
        t = datetime.fromisoformat(str(stamp).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)  # a stamp without a zone is UTC, like Herd's own


def _session_path(root):
    where = _git(root, "rev-parse", "--git-dir").decode().strip()
    return (Path(root) / where).resolve() / SESSION_FILE if where else None


def _see_session(command, cwd, log):
    """Remember the session log of a Bash command that runs herd.py, per checkout (follows a leading `cd <dir>`), and
    its /herd:run request. The hook reads the request here: it runs outside the Bash sandbox, and `herd init` inside
    it may be denied the log (a `denyRead` on the home folder)."""
    if "herd.py" not in command or not isinstance(log, str) or not log:
        return
    m = re.match(r"\s*cd\s+(\S+)\s*(?:&&|;)", command)
    where = Path(cwd) / m[1].strip("'\"") if m else Path(cwd)
    if where.is_dir() and (record := _session_path(where)):
        record.write_text(json.dumps({"log": log, "request": log_request(log), "models": model_changes(log)}))


def model_changes(path):
    """[[timestamp, model], ...] at each change of the main session's model in a session log: what the hook saw,
    for a herd command whose sandbox cannot read the log (issue #442). log_models over it gives the same models."""
    out = []
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, TypeError, ValueError):
        return out
    for line in raw:
        try:
            d = json.loads(line)
            model = d["message"]["model"] if d["type"] == "assistant" and not d.get("isSidechain") else None
            if isinstance(model, str) and model != "<synthetic>" and _when(d.get("timestamp")) is not None and (
                    not out or out[-1][1] != model):
                out.append([d["timestamp"], model])
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
    return out


def seen_models(changes, since=None, until=None):
    """log_models for the model changes the hook recorded: the model in use at `since`, then each change up to
    `until`."""
    before, out = [], []
    for stamp, model in changes if isinstance(changes, list) else []:
        at = _when(stamp)
        if at is None:
            continue
        if since and at < since:
            before = [model]
        elif not until or at <= until:
            out.append(model)
    return before + out


def _seen_session(root):
    record = _session_path(root)
    log = _state(record, {}).get("log") if record else None
    return log if isinstance(log, str) else None


# a slash command as Claude Code writes the human's message; anchored, so tags quoted inside a message never count
RUN_MESSAGE = re.compile(r"(?:<command-message>[^<]*</command-message>\s*)?<command-name>/herd:run</command-name>\s*"
                         r"(?:<command-message>[^<]*</command-message>\s*)?<command-args>(.*)</command-args>", re.DOTALL)


def log_request(path):
    """The arguments of the human's latest /herd:run message in a session log, verbatim, or None. Subagent and meta
    lines, tool results and bad lines are skipped; a missing log or a bare `/herd:run` gives None."""
    found = None
    try:
        with open(path, "rb") as log:  # by line: split only on newlines, a message may hold other line breaks
            for raw in log:
                if b"herd:run" not in raw:
                    continue
                try:
                    d = json.loads(raw)
                    if d["type"] != "user" or d.get("isSidechain") or d.get("isMeta"):
                        continue
                    content = d["message"]["content"]
                    texts = [content] if isinstance(content, str) else [
                        c["text"] for c in content if isinstance(c, dict) and c.get("type") == "text"]
                    for text in texts:
                        if m := RUN_MESSAGE.match(text):
                            found = m[1]
                except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                    continue
    except (OSError, TypeError, ValueError):  # ValueError: a NUL byte or a lone surrogate in the path
        return None
    return found if found and found.strip() else None


def _session_request(root):
    """The request the pre-init hook read from this checkout's session log. The hook rewrites its record right before
    `herd init`, so an old record is another run's (init run by hand) and gives None."""
    record = _session_path(root)
    try:
        fresh = time.time() - record.stat().st_mtime <= PREINIT_MAX_AGE
    except (OSError, AttributeError):
        return None
    request = _state(record, {}).get("request") if fresh else None
    return request if isinstance(request, str) else None


def has_answers(root, slug):
    try:
        return bool((_dir(root, slug) / "ANSWERS.md").read_text(errors="replace").strip())
    except OSError:
        return False


def design_fingerprint(root, slug):
    """A hash of the task's criteria and attack notes, or None when task.toml cannot be read."""
    try:
        crit = [[c.get(k) for k in ("id", "text", "source", "check")] for c in load_task(root, slug).get("criteria", [])]
        notes = [[n.get(k) for k in ("attack", "text", "check", "covered_by", "expect", *PROGRAM_FLAGS)]
                 for n in load_notes(root, slug) if n.get("attack")]
    except STATE_ERRORS:
        return None
    return hashlib.sha1(json.dumps([crit, notes], sort_keys=True, default=str).encode()).hexdigest()


def design_hook(root, hook):
    """Dispatch reviewer starts and stops. SubagentStop hook for herd-designer: record design.json from the subagent's own log. For herd-judge: record its
    verdicts on changed tests (herd_redtests). Prints nothing and never blocks. The task is this session's, in this
    checkout or a worktree started from it."""
    if isinstance(hook, dict) and hook.get("agent_type") in ("herd:herd-reviewer", "herd-reviewer"):
        return herd_review_hosts.dispatch(sys.modules[__name__], root, hook)
    if not isinstance(hook, dict) or hook.get("agent_type") not in (DESIGNER, herd_redtests.JUDGE):
        return
    main, log = hook.get("transcript_path"), hook.get("agent_transcript_path")
    try:  # where Claude Code keeps a subagent's log (spike S3): <session>/subagents/agent-<id>.jsonl
        home = Path(main).parent / Path(main).stem / "subagents" / f"agent-{hook.get('agent_id')}.jsonl"
        placed = os.path.realpath(home) == os.path.realpath(log)
    except (TypeError, ValueError):
        placed = False
    models = log_models(log, sidechain=True) if placed else []
    tasks = []
    for r in [Path(root)] + [Path(p) for p in elsewhere(root).values()]:
        slug = active_slug(r)
        if slug and (_dir(r, slug) / "task.toml").exists() and not cancelled(r, slug):
            tasks.append((r, slug))
    mine = [t for t in tasks if isinstance(main, str) and _owned_by(_state(_dir(*t) / "start.json", {}), main)]
    for r, slug in mine or [t for t in tasks if t[0] == Path(root)]:
        wanted = task_models(r, slug)
        if not wanted:
            continue
        if hook["agent_type"] == herd_redtests.JUDGE:
            on_design = bool(models) and all(model_matches(wanted["design"], m) for m in models)
            herd_redtests.record_verdicts(sys.modules[__name__], r, slug, models[-1] if models else None, on_design,
                                          herd_redtests.final_text(log, hook) if placed else "")
            continue
        rec = {"at": now(), "model": models[-1] if models else None, "design": wanted["design"],
               "matches": bool(models) and all(model_matches(wanted["design"], m) for m in models),
               "answers": has_answers(r, slug), "fingerprint": design_fingerprint(r, slug)}
        (_dir(r, slug) / "design.json").write_text(json.dumps(rec, indent=2) + "\n")


def own_design(root, slug):
    """The main session's model when it designed the task itself: every model it used from `herd init` to the first
    verify matches the design setting. Else None."""
    wanted, d = task_models(root, slug), _dir(root, slug)
    log = _state(d / "start.json", {}).get("session")
    try:
        since = _when((d / "started").read_text())
    except OSError:
        since = None
    if not wanted or not log or not since:
        return None
    until = _when(_state(d / "red.json", {}).get("at"))
    models = log_models(log, since=since, until=until)
    record = _state(_session_path(root) or Path(os.devnull), {}) if not models else {}
    if not models and record.get("log") == log:  # the sandbox denied this command the log: what the hook saw
        models = seen_models(record.get("models"), since=since, until=until)
    return models[-1] if models and all(model_matches(wanted["design"], m) for m in models) else None


def _route_of(root, slug):
    """The task's route, or None when its task.toml cannot be read."""
    try:
        return load_task(root, slug).get("route", "standard")
    except STATE_ERRORS:
        return None


def _standard(root, slug):
    """Whether the design rules apply: a standard or fix route task started on 0.14.0 or later."""
    return _route_of(root, slug) not in LIGHT_ROUTES and task_models(root, slug) is not None


def _hook_free_package():
    return Path(__file__).with_name("hook-free").is_file()


def _same_session(start):
    """Use the mode recorded at init, including Codex tasks created before hook-free packaging."""
    if start.get("host") == "codex":
        return "the Codex session"
    if start.get("hook_free") is True:
        return "this session"
    return None


def design_problems(root, slug):
    """Why the design does not count. A designer that ran decides; without one, the main session's own design."""
    if not _standard(root, slug):
        return []
    d = _dir(root, slug)
    if _same_session(_state(d / "start.json", {})):
        return [] if has_answers(root, slug) or not rule_on("answers-missing") else [
            f"ANSWERS.md is missing or empty in {d}: answer `herd design-brief` there"]
    model = task_models(root, slug)["design"]
    spawn = f"spawn {DESIGNER} with model {model} (see the run skill)"
    out = [] if has_answers(root, slug) or not rule_on("answers-missing") else [
        f"ANSWERS.md is missing or empty in {d}: answer `herd design-brief` there, then {spawn}"]
    if (d / "design.json").exists():
        rec = _state(d / "design.json", {})
        if not model_matches(model, rec.get("model")) or rec.get("matches") is not True:
            if rule_on("design-wrong-model"):
                out.append(f"the herd-designer ran on {rec.get('model') or 'an unknown model'}, not {model}: {spawn}")
        elif rec.get("answers") is not True and rule_on("design-stopped"):
            out.append(f"the herd-designer stopped without ANSWERS.md: {spawn}")
    elif not own_design(root, slug) and rule_on("design-missing"):
        out.append(f"no design on {model}: no design.json from a herd-designer, and this session is not seen on "
                   f"{model}: {spawn}")
    return out


def design_line(root, slug):
    """`Design: <model>, ...` for the report, or None."""
    if not _standard(root, slug):
        return None
    asked, path = task_models(root, slug)["design"], _dir(root, slug) / "design.json"
    if session := _same_session(_state(path.parent / "start.json", {})):
        return f"Design: {session.removeprefix('the ')} (model attribution unavailable)" if has_answers(root, slug) else None
    if not path.exists():
        model = own_design(root, slug)
        return f"Design: {model}, in the main session ({asked} asked)" if model else None
    rec = _state(path, {})
    changed = rec.get("fingerprint") != design_fingerprint(root, slug)
    return (f"Design: {rec.get('model')}, herd-designer ({asked} asked)"
            + ("; criteria or attack notes changed after it stopped" if changed else ""))


def routing(root, slug=None):
    """What `herd status` says: the two models, and whether to design and build here or in a subagent."""
    models = (task_models(root, slug) if slug else None) or read_models(root)
    start = (_state(_dir(root, slug) / "start.json", {}) if slug else
             {"host": os.environ.get("HERD_HOST"), "hook_free": _hook_free_package()})
    review = [f"Review: herd-reviewer requested on {models['review']}"] if models.get("review") else []
    if session := _same_session(start):
        if start.get("hook_free") is True and start.get("host") != "codex":
            return [f"{label}: here, in {session}, which must run on Sonnet (Herd cannot see its model)"
                    for label in ("Design", "Build")]
        return [f"Design: here, in {session}", f"Build: here, in {session}"] + review
    log = _seen_session(root) or start.get("session")
    seen = log_models(log)[-1:] if log else []
    source = ("(converted from the fix route)" if start.get("converted") else
              "(fix route)" if slug and _route_of(root, slug) == "fix" else "(herd.toml [models])")
    out = [f"Models: design {models['design']}, build {models['build']} {source}"
           + (f"; this session: {seen[0]}" if seen else "")]
    light = _route_of(root, slug) if slug else None
    for step, agent, label in (("design", DESIGNER, "Design"), ("build", BUILDER, "Build")):
        want = models[step]
        if step == "design" and light in LIGHT_ROUTES:
            out.append(f"Design: none ({light} route: no design step and no attacks)")
        elif seen and model_matches(want, seen[0]):
            out.append(f"{label}: here, in this session (its model matches {want})")
        else:
            out.append(f"{label}: spawn {agent} with model {want}" + (
                "" if seen else f", unless your model is {want} (Herd has not seen this session's model)"
                if step == "build" else " (Herd has not seen this session's model)"))
    return out + review


# ---- task -----------------------------------------------------------------

def suggested_route(root, rec):
    """(route, why) for `herd triage` and `herd init`: the repository's tracked code and the record's floor, never
    the words of the request (issue #301)."""
    tracked = [p for p in _git(root, "ls-files").decode().splitlines() if is_code(p, root)]
    return herd_triage.suggest_route(rec, tracked)


def _route_pick(root, goal, request, route, quick_check, fix_check, docs_check=None):
    """(route line or None, why --standard overrode a suggested fix or None, whether init picked a fix task)."""
    if fix_check is not None:
        return "route: fix (--fix)", None, False
    if docs_check is not None:
        return "route: docs (--docs)", None, False
    if route is None or quick_check is not None:
        return None, None, False
    toml = Path(root) / "herd.toml"
    got, why = suggested_route(root, herd_triage.build_record(
        "task", 0, goal + "\n" + (request or ""), {}, toml.read_text() if toml.exists() else ""))
    if got == "standard":
        return f"route: standard ({why})", None, False
    if route == "standard":
        return f"route: standard (--standard; triage suggested fix: {why})", why, False
    return f"route: fix (from triage: {why})", None, True


def _task_text(root, goal, request, quick_check, fix_check, docs_check=None):
    """The task.toml of a quick, fix or docs task. A high risk floor is refused: quick reads the goal, fix and docs
    the goal and request."""
    given = [(f, c) for f, c in (("quick", quick_check), ("fix", fix_check), ("docs", docs_check)) if c is not None]
    if not given:
        return TEMPLATE.format(goal=json.dumps(goal))
    if len(given) > 1:
        raise ValueError(" and ".join(f"--{f}" for f, _ in given) + " are separate routes: give one")
    flag, check = given[0]
    if not check.strip():
        raise ValueError(f"--{flag} needs a non-empty check")
    toml_path = Path(root) / "herd.toml"
    read = goal if flag == "quick" else goal + "\n" + (request or "")
    rec = herd_triage.build_record("task", 0, read, {}, toml_path.read_text() if toml_path.exists() else "")
    if rec["risk"]["floor"] == "high":
        raise ValueError(f"risk floor is high: use the full criteria flow, not --{flag}")
    if flag in ("quick", "docs"):
        return (QUICK if flag == "quick" else DOCS).format(goal=json.dumps(goal), check=json.dumps(check))
    return FIX.format(goal=json.dumps(goal), check=json.dumps(check))


def init_task(root, slug, goal, quick_check=None, request=None, seen_in=None, fix_check=None, route=None,
              docs_check=None):
    """Create a task. quick_check makes a one-criterion `quick` task (refused at a high risk floor); fix_check makes
    a `fix` task (issue #288: the check is C1, Haiku for design and build, refused at a high floor from the goal and
    the request); docs_check makes a `docs` task (issue #227: no design step and no attacks, only docs files may
    change, refused at a high floor from the goal and the request).

    route is the CLI's choice (issue #301): "auto" makes a fix task when `herd triage` suggests fix for the goal and
    the request, else standard; "standard" is the override (--standard). None keeps the library default: standard,
    or fix with fix_check. With quick_check or fix_check, route is not read, and "standard" is refused.

    request is the human's message, verbatim: human criteria must quote it (see human_unquoted). The /herd:run
    message in the session log wins over it; a differing request is kept as a decision note. seen_in is the checkout
    whose session record to read (the one that started a worktree). Returns the source used, or None.
    """
    if not SLUG.fullmatch(slug):
        raise ValueError("slug must be lower-case letters, digits and dashes (max 41 chars)")
    d = _dir(root, slug)
    if d.exists():
        raise ValueError(f"task {slug} already exists")
    if route == "standard" and (quick_check is not None or fix_check is not None or docs_check is not None):
        raise ValueError("--standard is the override of the route: it cannot be given with --quick, --fix or --docs")
    codex = os.environ.get("HERD_HOST") == "codex"
    hook_free = _hook_free_package()
    session = None if codex or hook_free else _seen_session(seen_in or root)
    logged = None if codex or hook_free else _session_request(seen_in or root)
    claimed = request
    source = "the session log" if logged is not None else "--request" if request is not None else None
    request = logged if logged is not None else request
    line, overrode, auto = _route_pick(root, goal, request, route, quick_check, fix_check, docs_check)
    text = (FIX.format(goal=json.dumps(goal), check='""') if auto  # C1's check is the agent's to write
            else _task_text(root, goal, request, quick_check, fix_check, docs_check))
    fix = auto or fix_check is not None
    _no_other_active(root)
    standard = read_models(root)  # refused before anything is written
    herd_preflight.require(root)  # customer prerequisites, before task state writes
    with lifecycle_lock(root):  # held through the baseline run: an overlapping init waits, then is refused
        if d.exists():
            raise ValueError(f"task {slug} already exists")
        _no_other_active(root)  # again under the lock: another init may have finished meanwhile (issue #431)
        models = FIX_MODELS | explicit_models(root) if fix else standard
        if hook_free and not codex:  # the hook-free Claude package: one Sonnet session, no model split
            models = HOOK_FREE_MODELS
        head = _git(root, "rev-parse", "HEAD").decode().strip() or None  # red first: what changed since here
        # a suite Herd can select tests from is not run here: `herd done` runs it once (herd_regression.lazy)
        regression = herd_regression.lazy(root, head) or herd_regression.baseline(root, INIT_BASELINE_S)
        if head and herd_regression.over_budget(regression, INIT_BASELINE_S):  # `herd done` takes it, synchronously
            regression = dict(regression, commit=herd_regression.snapshot(root, head), reason=(
                f"the suite took over {INIT_BASELINE_S} s at herd init: herd done runs it on the start commit"))
        d.mkdir(parents=True)
        (d / "task.toml").write_text(text)
        (d / "started").write_text(now() + "\n")
        toml_path = Path(root) / "herd.toml"
        risk = herd_triage.build_record("task", 0, goal + "\n" + (request or ""), {},
                                        toml_path.read_text() if toml_path.exists() else "")["risk"]["effective"]
        # ponytail: hashes every uncommitted file once at init (about 1 s per 20k small files); a git stat cache if slower
        changed = changed_since(root, head) or []
        record = None if hook_free else _preinit_path(seen_in or root, slug, codex=codex)
        thread = os.environ.get("CODEX_THREAD_ID")
        owner = {"codex_session": thread} if codex and thread else {}
        edits = _take_preinit(root, record, changed, owner)  # what this session edited before init is the agent's
        dirty = {f: _file_sha(root, f) for f in changed if f not in edits}  # already there: not the agent's,
        # a fix or docs task keeps its route in start.json: load_task applies it, so editing task.toml cannot leave it
        kept = ({"route": "fix", "standard_models": standard} if fix else {"route": "docs"} if docs_check is not None
                else {}) | ({"route_line": line} if line else {})
        (d / "start.json").write_text(json.dumps({"head": head, "risk": risk, "dirty": dirty,  # while unchanged
                                                  "stashes": _stash_shas(root), "models": models, "owned": 1,
                                                  "regression": regression}
                                                 | ({"host": "codex", **owner} if codex else {})
                                                 | ({"hook_free": True} if hook_free else {})
                                                 | ({"session": session} if session else {})
                                                 | ({"agent_edits": edits} if edits else {}) | kept)
                                      + "\n")
        if request is not None:
            (d / "request.md").write_bytes(request.encode("utf-8", "replace"))  # as is: no newline translation
        (Path(root) / ".herd" / "active").write_text(slug + "\n")
        if logged is not None and claimed is not None and claimed.split() not in ([], logged.split()):
            add_note(root, slug, "decision", "request.md holds the /herd:run message from the session log, not "
                     "--request; the human's words win; --request was: " + " ".join(claimed.split()))
        if overrode:
            add_note(root, slug, "decision", f"--standard overrides the route triage suggested (fix: {overrode}): the "
                     "task is standard, with the standard models")
    return source


def _no_other_active(root):
    other = active_slug(root)
    if other and _dir(root, other).exists() and not cancelled(root, other):
        raise ValueError(f"task {other} is still active in this checkout: finish it (`herd done`), cancel it, "
                         f"or start this one in its own worktree with --worktree")


def cancel_task(root, slug, reason=""):
    """Abandon a task. Its files stay as a record, and the task is no longer active."""
    d = _dir(root, slug)
    if not (d / "task.toml").exists():
        raise ValueError(f"no task {slug}")
    with lifecycle_lock(root):  # never between done's last check and its write (issue #431)
        _cancel_locked(root, slug, d, reason)


def _cancel_locked(root, slug, d, reason):
    (d / "cancelled").write_text(json.dumps({"at": now(), "reason": reason.strip()}) + "\n")
    if active_slug(root) == slug:  # a task already done or cancelled keeps the record it has: only an active one is stopped
        try:
            write_stop(root, slug, reason.strip())
        except Exception as e:  # noqa: BLE001 - the cancel stands: only the record is lost
            print(f"herd: could not write stopped.json: {e}", file=sys.stderr)
        (Path(root) / ".herd" / "active").unlink()


def _to_standard(root, slug, start):
    """`herd reopen --standard`: change start (route and models) and return the new task.toml text. Before the red run
    the standard models apply; after it the design model already used stays."""
    old = load_task(root, slug).get("route")
    if old not in ("fix", "docs"):
        raise ValueError(f"task {slug} is not a fix task or a docs task")
    d = _dir(root, slug)
    models = dict(start.get("standard_models") or read_models(root))
    if (d / "red.json").exists():
        models["design"] = (start.get("models") or {}).get("design", models["design"])
    start.pop("route", None)
    start.update(models=models, converted=True)
    line = f'route = "standard"  # converted from the {old} route {now()}'
    text, found = re.subn(r"(?m)^route[ \t]*=.*$", line, (d / "task.toml").read_text(), count=1)
    return text if found else f"{line}\n{text}"


def reopen_task(root, slug, standard=False):
    """Make a finished task active again for this session (issue #145): start.json keeps the `session` that ran
    `herd init` and adds this one to `sessions`, so the design hook counts it as the task's. The
    evidence is still tied to the work by its content id, so a new edit makes it stale and `herd done` must pass
    again. Returns the session log recorded, or None.

    standard (issue #301): a fix task becomes a standard task in place; criteria, red, frozen and evidence files
    stay. Every refusal happens before anything is written."""
    d = _dir(root, slug)
    if not SLUG.fullmatch(slug) or not (d / "task.toml").exists():
        raise ValueError(f"no task {slug}")
    with lifecycle_lock(root):  # its active check and its write are one step (issue #431)
        return _reopen_locked(root, slug, d, standard)


def _reopen_locked(root, slug, d, standard):
    if cancelled(root, slug):
        raise ValueError(f"task {slug} was cancelled: start a new one with `herd init`")
    other = active_slug(root)
    if other and other != slug and _dir(root, other).exists() and not cancelled(root, other):
        raise ValueError(f"task {other} is still active in this checkout: finish it (`herd done`) or cancel it first")
    start = _state(d / "start.json", None)
    if start is None:
        raise ValueError(f"start.json of task {slug} is missing or unreadable: start a new task with `herd init`")
    herd_preflight.require(root)
    route = load_task(root, slug).get("route") if standard else None
    toml = _to_standard(root, slug, start) if standard else None  # refused before anything is written
    same_session = _same_session(start)
    session = None if same_session else _seen_session(root)
    new = bool(session) and not _owned_by(start, session)
    if new:
        kept = start.get("sessions") if isinstance(start.get("sessions"), list) else []
        start["sessions"] = [s for s in kept if isinstance(s, str)] + [session]
    thread = os.environ.get("CODEX_THREAD_ID") if start.get("host") == "codex" else None
    if thread and os.environ.get("HERD_HOST") == "codex":
        start["codex_session"] = thread
        new = True
    if new or standard:
        (d / "start.json").write_text(json.dumps(start) + "\n")
    (Path(root) / ".herd" / "active").write_text(slug + "\n")
    if standard:
        (d / "task.toml").write_text(toml)
        roles = (f"design and build in {same_session}" if same_session else
                 f"design {start['models']['design']}, build {start['models']['build']}")
        add_note(root, slug, "decision", f"herd reopen --standard turned the {route} task into a standard task: "
                 + ("no diff limit; " if route == "fix" else "design, attacks and code allowed; ") + roles)
    return session


def cancelled(root, slug):
    """The cancel record, or None. Only a file counts: a folder of that name (made to break the guard) does not."""
    p = _dir(root, slug) / "cancelled"
    return _state(p, {"reason": "(record unreadable)"}) if p.is_file() else None


def _branch(root):
    return _git(root, "rev-parse", "--abbrev-ref", "HEAD").decode().strip()


def task_branch_name(root, slug):
    """The branch a task works on: the one `herd init --branch` stored in the task folder, else `herd/<slug>`."""
    try:
        stored = (_dir(root, slug) / "branch").read_text().strip()
    except (OSError, ValueError):  # missing, or bytes that are not text
        stored = ""
    return stored or f"herd/{slug}"


def _task_on_branch(root, branch):
    """The slug of the task whose own branch is `branch` (`herd/<slug>` or a stored `--branch` name), else None."""
    tasks = _dir(root, "x").parent
    for d in sorted(tasks.iterdir()) if tasks.is_dir() else []:
        if d.is_dir() and task_branch_name(root, d.name) == branch:
            return d.name
    return None


def _pr_base(root, branch):
    """The branch `herd pr` targets for a task cut from `branch`: `branch` itself, or, when `branch` is not on its
    remote but tracks a remote branch (as `git worktree add -b work <path> origin/main` makes it), that branch.
    An unpushed task branch (`herd/<slug>` or a `--branch` name) passes on the base its task recorded."""
    other = _task_on_branch(root, branch)
    if other and not _git(root, "branch", "-r", "--list", f"*/{branch}"):
        # cut from an unpushed task branch (a cancelled task's, issue #184): keep what that task targeted
        try:
            recorded = (_dir(root, other) / "base").read_text().strip()
        except (OSError, ValueError):  # missing, or bytes that are not text
            recorded = ""
        if recorded and _git(root, "for-each-ref", "--count=1", f"refs/heads/{recorded}", f"refs/remotes/*/{recorded}"):
            return recorded  # a base that no longer exists is ignored: the logic below decides
    upstream = _git(root, "rev-parse", "--abbrev-ref", f"{branch}@{{upstream}}").decode().strip()
    remote, _, name = upstream.partition("/")
    if name and not _git(root, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{branch}"):
        return name
    return branch


def _gitpath(root, what):
    out = _git(root, "rev-parse", what).decode().strip()
    return str((Path(root) / out).resolve()) if out else ""  # older git prints these relative to root


def toplevel(path):
    """The work tree root that contains path, or path itself outside git."""
    top = _git(path, "rev-parse", "--show-toplevel").decode().strip()
    return Path(top) if top else Path(path)


def find_root(path):
    """The nearest folder up to the work tree root that has `.herd/` or `herd.toml`, else the work tree root.

    A project in a subfolder of a repository (a monorepo package) keeps its own `.herd/`.
    """
    path = Path(path).resolve()
    plain = not (os.environ.get("GIT_DIR") or os.environ.get("GIT_WORK_TREE"))
    for d in (path, *path.parents):
        if (d / ".herd").is_dir() or (d / "herd.toml").is_file():
            return d
        if plain and (d / ".git").exists():  # the work tree root: no git process needed to find it
            return d
    top = toplevel(path).resolve()  # not found by walking up (git environment variables, bare setups)
    for d in (path, *path.parents):
        if (d / ".herd").is_dir() or (d / "herd.toml").is_file():
            return d
        if d == top:
            break
    return top


def _main_checkout(root):
    """The repository's main work tree (the first `git worktree list` entry), also for submodules."""
    first = _git(root, "worktree", "list", "--porcelain").decode().splitlines()[:1]
    return Path(first[0].split(" ", 1)[1]) if first and first[0].startswith("worktree ") else toplevel(root)


def _ignore_locally(root, patterns):
    """Add patterns to the repository's own `info/exclude` (never committed) when missing."""
    exclude = Path(_gitpath(root, "--git-common-dir")) / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    have = exclude.read_text().splitlines() if exclude.exists() else []
    missing = [p for p in patterns if p not in have]
    if missing:
        with exclude.open("a") as fh:
            fh.write("".join(f"{p}\n" for p in missing))


def check_branch_option(root, name, worktree=False):
    """Refuse a `--branch` name before a task is made: not a valid branch name, the default branch, or a branch that
    exists already (a plain init may stay on the current one; a worktree needs a new one)."""
    if not _git(root, "rev-parse", "--git-dir"):
        raise ValueError("--branch needs a git repository")
    p = subprocess.run(["git", "check-ref-format", "--branch", name], cwd=root, capture_output=True, text=True)
    if p.returncode or p.stdout.strip() != name or name.startswith(("@", "-")):
        raise ValueError(f"--branch `{name}` is not a valid git branch name")
    head = _git(root, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD").decode().strip().removeprefix("origin/")
    if name in {"main", "master", head}:
        raise ValueError(f"--branch `{name}` is the base branch: pick a branch of its own for the task")
    if _git(root, "rev-parse", "--verify", "-q", f"refs/heads/{name}") and (worktree or _branch(root) != name):
        raise ValueError(f"branch `{name}` exists already: pick a new name"
                         + ("" if worktree else ", or switch to it first and run init there"))


def task_branch(root, slug, branch=None):
    """Put a plain init's work on its own branch, `branch` (from `--branch`) or herd/<slug>, cut from the current one
    (uncommitted changes come along). Returns (base branch or None, warning or None); outside git it does nothing."""
    if not _git(root, "rev-parse", "--git-dir"):
        return None, None
    name = branch or f"herd/{slug}"
    base = _branch(root)
    if branch:
        (_dir(root, slug) / "branch").write_text(name + "\n")
    if base == name:
        return None, None
    if base in ("", "HEAD"):
        return None, f"HEAD is detached or the repository has no commit yet: create branch {name} yourself"
    p = subprocess.run(["git", "switch", "-c", name], cwd=root, capture_output=True, text=True)
    if p.returncode:
        return None, f"could not create branch {name}: {p.stderr.strip()[-200:]}"
    (_dir(root, slug) / "base").write_text(_pr_base(root, base) + "\n")  # `herd pr` targets it
    return base, None


def _toml_section(root, name):
    """herd.toml's `[name]` table, or {} when the file, the table or its bytes are missing or broken (the lenient
    readers: worktree, pr, guard, lint)."""
    try:
        cfg = tomllib.loads((Path(root) / "herd.toml").read_text()).get(name)
    except (OSError, ValueError):  # ValueError: bad TOML or bytes that are not UTF-8
        return {}
    return cfg if isinstance(cfg, dict) else {}


def _timeout(value, default):
    """A timeout in seconds from a config or task file: a positive number, else default."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else default


def worktree_required(root):
    return _toml_section(root, "worktree").get("required") is True


def check_worktree_rule(root, slug, branch=None):
    """With `[worktree] required = true`, a plain init must run in a linked worktree on the task's branch."""
    if not worktree_required(root):
        return
    linked = _gitpath(root, "--git-dir") != _gitpath(root, "--git-common-dir")
    want = branch or task_branch_name(root, slug)
    if not linked or _branch(root) != want:
        raise ValueError(f"herd.toml requires each task in its own worktree on {want}: "
                         f"run `herd init {slug} \"<goal>\" --worktree` instead")


def init_worktree(root, slug, goal, quick_check=None, request=None, branch=None, fix_check=None, route=None,
                  docs_check=None):
    """Start a task on a new branch (`branch`, else herd/<slug>) in its own worktree, cut from the current local branch.

    Returns (path, base branch, whether uncommitted changes were left behind in the starting checkout, the request's
    source or None).
    """
    if not SLUG.fullmatch(slug):
        raise ValueError("slug must be lower-case letters, digits and dashes (max 41 chars)")
    name = branch or f"herd/{slug}"
    base = _branch(root)
    if base in ("", "HEAD"):
        raise ValueError("start from a local branch: HEAD is detached or the repository has no commit yet")
    # other agents' worktrees and every checkout's Herd state stay out of `git status` and `git add -A`
    _ignore_locally(root, [f"/{WORKTREES}/", ".herd/"])
    tree = _main_checkout(root) / WORKTREES / f"herd-{slug}"
    # git reads every worktree's admin files during `worktree add` and fails on one that a parallel
    # add has half written, so parallel inits take turns for this one call
    with open(Path(_gitpath(root, "--git-common-dir")) / "herd-worktree.lock", "a") as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)  # released when the file closes
        p = subprocess.run(["git", "worktree", "add", "-b", name, str(tree), "HEAD"],
                           cwd=root, capture_output=True, text=True)
    if p.returncode:
        raise ValueError(f"git worktree add failed: {p.stderr.strip()[-300:]}")
    path = tree / Path(root).resolve().relative_to(toplevel(root).resolve())  # same subfolder as the project
    try:
        source = init_task(path, slug, goal, quick_check=quick_check, request=request, seen_in=root,
                           fix_check=fix_check, route=route, docs_check=docs_check)
        (_dir(path, slug) / "base").write_text(_pr_base(root, base) + "\n")
        if branch:
            (_dir(path, slug) / "branch").write_text(name + "\n")
    except Exception:  # undo only what this call made: its own new worktree and branch
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=root, capture_output=True)
        subprocess.run(["git", "branch", "-D", name], cwd=root, capture_output=True)
        raise
    pointer = Path(root) / ".herd" / "elsewhere"
    pointer.mkdir(parents=True, exist_ok=True)
    (pointer / slug).write_text(str(path) + "\n")  # one file per task: safe when several inits run at once
    left = bool(_git(root, "status", "--porcelain", "--", *OWN_FILES).strip())
    return path, base, left, source


def elsewhere(root):
    """Tasks started from this checkout that live in their own worktree: {slug: path}."""
    d = Path(root) / ".herd" / "elsewhere"
    found = {p.name: p.read_text().strip() for p in sorted(d.iterdir())} if d.exists() else {}
    return {k: v for k, v in found.items() if Path(v).exists()}  # a removed worktree is forgotten


def load_task(root, slug):
    task = tomllib.loads((_dir(root, slug) / "task.toml").read_text())
    kept = _state(_dir(root, slug) / "start.json", {}).get("route")
    if kept in ("fix", "docs"):  # set by init: editing task.toml cannot leave it
        task["route"] = kept
    return task


def valid_task(root, slug):
    """task.toml, or ValueError with every problem validate_task finds."""
    task = load_task(root, slug)
    errs = validate_task(task)
    if errs:
        raise ValueError("; ".join(errs))
    return task


def validate_task(task):  # noqa: C901
    errs, seen = [], set()
    if not str(task.get("goal", "")).strip():
        errs.append("goal is empty")
    crit = task.get("criteria", [])
    if not isinstance(crit, list) or not all(isinstance(c, dict) for c in crit):
        return errs + ["criteria must be [[criteria]] tables"]
    if not crit:
        errs.append("no criteria: add at least one [[criteria]] block")
    route = task.get("route", "standard")
    if route not in ("quick", "standard", "fix", "docs"):
        errs.append("route must be quick, standard, fix or docs")
    elif route == "docs" and not any(str(c.get("check", "")).strip() for c in crit):
        errs.append("docs route needs a criterion with a runnable check")
    elif route == "quick":
        if len(crit) != 1:
            errs.append("quick route needs exactly one criterion")
        elif not str(crit[0].get("check", "")).strip():
            errs.append("quick route needs a runnable check")
    for key in ("test_budget", "known_limits"):
        if key in task and not isinstance(task[key], str):
            errs.append(f"{key}: must be a string")
    for c in crit:
        cid = c.get("id", "?")
        if not c.get("id"):
            errs.append("a criterion has no id")
        if cid in seen:
            errs.append(f"duplicate criterion id {cid}")
        seen.add(cid)
        if not str(c.get("text", "")).strip():
            errs.append(f"{cid}: text is empty")
        if c.get("source") not in SOURCES:
            errs.append(f"{cid}: source must be one of {SOURCES}")
        if not isinstance(c.get("check"), str):
            errs.append(f"{cid}: check is missing (use an empty string for unchecked)")
        if "coverage" in c and not isinstance(c["coverage"], str):
            errs.append(f"{cid}: coverage must be a string")
        if "timeout_s" in c and _timeout(c["timeout_s"], None) is None:
            errs.append(f"{cid}: timeout_s must be a number of seconds above 0")
    return errs


QUOTES = str.maketrans({c: None for c in "'\"`\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u00ab\u00bb\u2039\u203a"})


def _squash(s, markers=True):
    """Text as a quote compares it: what copying from Markdown, chat or a terminal changes is dropped (Unicode
    forms, case, spacing and line wraps, quotes, emphasis, code ticks, escapes, link targets, spaced dashes,
    sentence punctuation and, with markers, line-start list, heading and quote markers). Words, numbers,
    identifiers (max_len) and operators (<, >=, !=, 2*3) stay."""
    s = unicodedata.normalize("NFKC", str(s)).casefold()
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)  # [text](url) -> text
    s = re.sub(r"\\([^\w\s])", r"\1", s)  # Markdown escapes: \* -> *
    if markers:  # the request's Markdown; a criterion that starts with `> 5` keeps it
        s = re.sub(r"(?m)^[ \t]*(?:>[ \t]*)*(?:#{1,6}[ \t]+|[-*+][ \t]+|\d+[.)][ \t]+)?", "", s)
    s = re.sub(r"(?<!\w)[*_~]+|[*_~]+(?!\w)", "", s.translate(QUOTES))  # emphasis at a word's edge, not 2*3 or a_b
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)  # every dash and minus is a hyphen
    s = re.sub(r"(?:^|(?<=\s))-+(?=\s|$)", " ", s)  # a spaced dash is punctuation
    s = re.sub(r"[.,;:!?\u2026]+(?=\s|$)", " ", s)  # sentence punctuation, not 20.5, a:b or !=
    return re.sub(r"\s+", " ", s).strip()


def _quotes(text, source):
    """text is a verbatim quote of source, as _squash compares them; an empty quote quotes nothing."""
    return _holds(_squash(source), _squash(text, markers=False))


def _holds(source, t):
    """Whether the squashed source holds the squashed text t, in whole words and numbers: `return 1` is not in
    `return 10`, `return 1.5`, `1-2` or `1,000`."""
    edge_l, edge_r = r"(?<!\w)(?<!\w[.,/:-])", r"(?!\w)(?![.,/:-]\w)"
    return bool(t) and re.search(edge_l + re.escape(t) + edge_r, source) is not None


def corrections(frozen, snapshot, request):
    """{"corrected": ids, "removed": ids} when the human criteria changed after the first verify only toward the
    request's words, else None. That holds when every human criterion now quotes the request, and every frozen human
    text that quoted it, or that the human reworded with a note, is still inside some human criterion (so none of the
    human's words was narrowed or dropped); a frozen text that did not quote the request was never the human's words.
    Removing a human criterion, or turning it agent-proposed, still needs the human's note. Only criteria whose text
    changed in words under an id frozen before are re-frozen, check included: a text unchanged but for case, spacing or
    punctuation keeps its frozen check, so a weakened check there still needs the note; a new id stays "added"."""
    now = {cid: s for cid, s in snapshot.items() if s["source"] == "human"}
    old = {cid: c for cid, c in frozen.items() if isinstance(c, dict) and c.get("source") == "human"}
    if not now or not all(_quotes(s["text"], request) for s in now.values()):
        return None
    if not all(any(_quotes(c.get("text", ""), s["text"]) for s in now.values())  # the human's words, kept
               for c in old.values() if _quotes(c.get("text", ""), request) or c.get("by_note")):
        return None
    if any(cid not in now for cid in old):  # removed, or turned agent-proposed: its check goes with it, so ask
        return None
    changed = sorted(cid for cid, s in now.items() if isinstance(frozen.get(cid), dict)  # a new id stays "added"
                     and (_squash(frozen[cid].get("text", "")) != _squash(s["text"])
                          or frozen[cid].get("source") != "human"))
    return {"corrected": changed} if changed else None


def human_unquoted(task, request, notes=()):
    """Ids of `human` criteria whose text is not a verbatim quote of the request, nor of a `human-change` note
    for that id (the human's own rewording, the note the frozen-criteria rule accepts). None if no request."""
    if request is None:
        return None
    changes = {}
    for n in notes:
        if n.get("kind") == "human-change":
            changes.setdefault(str(n.get("text", "")).split(":", 1)[0].strip(), []).append(str(n.get("text", "")))
    return [c.get("id", "?") for c in task.get("criteria", [])
            if c.get("source") == "human" and not any(_quotes(str(c.get("text", "")), src)
                                                      for src in [request] + changes.get(c.get("id"), []))]


CRITERIA_HEADING = re.compile(r"(?:#{1,6}[ \t]+)?[*_]*(?:(?:success|acceptance)[ \t]+criteria|expected"
                              r"(?:[ \t]+(?:behaviou?r|results?|outcome))?)[*_]*[ \t]*:?[*_]*[ \t]*", re.I)
# A bug report template's next section, seen while no item of an `Expected behavior` section has come yet: what follows
# describes the reporter's machine or project ("- OS: Mac"), not the wanted behaviour (sphinx-8595). Only these names
# end the section, so an unknown line before a list still reads as an intro and its items still count.
REPORT_HEADING = re.compile(r"[*_]*(?:environment(?:[ \t]+(?:info(?:rmation)?|details?))?|(?:system|version)[ \t]+"
                            r"info(?:rmation)?|your[ \t]+(?:project|environment)|screenshots?|additional[ \t]+context)"
                            r"[*_]*[ \t]*:?[*_]*", re.I)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[^a-z\s])")  # a sentence ends at . ! or ? before a word that is not lower case
LIST_ITEM = re.compile(r"(?:[-*+]|\d+[.)])[ \t]+(.*)")


# A Markdown heading over a list of required behaviour (`## Behaviour ...`, `## Exact output`, `## Requirements`) that
# is not a success-criteria heading: every sentence of its items needs a criterion (rule request-spec-missing).
SPEC_HEADING = re.compile(r"#{1,6}[ \t]+[*_]*(?:behaviou?rs?|exact[ \t]+output|requirements?)\b.*", re.I)


def request_items(request, heading=None):
    """The items listed under a `Success criteria` or `Acceptance criteria` heading of the request (a Markdown
    heading, a bold line or a line ending in a colon), each with its wrapped and indented lines joined. An intro line
    may come first; the list ends at the next heading or at an unindented line after it that is not an item. An
    `Expected` section also ends at a bug report's own next section (REPORT_HEADING). [] when the request lists none.
    heading: another test of the heading line (spec_items)."""
    items, inside, expected = [], False, False
    for line in (request or "").splitlines():
        if heading(line.strip()) if heading else CRITERIA_HEADING.fullmatch(line.strip()):
            inside, expected = True, heading is None and "expected" in line.lower()
            continue
        if not inside or not line.strip():
            continue
        item = LIST_ITEM.fullmatch(line.strip())
        if line.lstrip().startswith("#") or expected and REPORT_HEADING.fullmatch(line.strip()):
            inside = False
        elif item and not line[0].isspace():
            items.append(item.group(1).strip())
        elif items and line[0].isspace():  # a wrapped line or a sub-point belongs to the item above
            items[-1] += " " + line.strip()
        elif items:  # an unindented paragraph ends the list
            inside = False
    return items


def item_sentences(item):
    """The sentences of a listed item, its `check:` part left out: each names a case the request asks for."""
    text = re.split(r"\bcheck:", item, maxsplit=1)[0].strip()
    return [x for x in (y.strip() for y in SENTENCE_END.split(text)) if _squash(x)]


def request_uncovered(task, request, notes=()):
    """The sentences of the request's listed success criteria (request_items, item_sentences) that no `human`
    criterion's text holds, nor a `human-change` note (the human dropped or reworded it). Every sentence counts, so
    the cases an item names after its first sentence are not dropped (0.21.7). None if no request. A request that
    lists none gives []: free text is not parsed for criteria."""
    if request is None:
        return None
    human = [str(c.get("text", "")) for c in task.get("criteria", []) if c.get("source") == "human"]
    changes = [str(n.get("text", "")) for n in notes if n.get("kind") == "human-change"]
    return [x for item in request_items(request) for x in item_sentences(item)
            if not any(_quotes(x, t) for t in human + changes)]


def spec_items(request):
    """The items listed under a SPEC_HEADING of the request: the behaviour it states besides its success criteria."""
    return request_items(request, lambda line: bool(SPEC_HEADING.fullmatch(line))
                         and not CRITERIA_HEADING.fullmatch(line))


def _spec_quoting(task, item):
    return [c for c in task.get("criteria", []) if any(_quotes(x, str(c.get("text", ""))) for x in item_sentences(item))]


def request_spec_uncovered(task, request, notes=()):
    """Rule request-spec-missing (0.24.13): the sentences of the request's spec items (spec_items) that no criterion's
    text holds, of any source, nor a `human-change` note. None if no request. In the 0.24.12 eval, 3 of 5 false dones
    left a stated behaviour (a tail kept byte for byte, the base file after init) with no criterion."""
    if request is None:
        return None
    texts = [str(c.get("text", "")) for c in task.get("criteria", [])]
    texts += [str(n.get("text", "")) for n in notes if n.get("kind") == "human-change"]
    return [x for item in spec_items(request) for x in item_sentences(item) if not any(_quotes(x, t) for t in texts)]


def request_spec_shared(task, request):
    """Rule request-spec-shared: groups of spec items (their first sentence) whose quoting criteria run the very same
    checks (_check_key), so no check tells one stated behaviour from the other. [] if no request."""
    by = {}
    for item in spec_items(request) if request else []:
        keys = frozenset(_check_key(c.get("check") or "") for c in _spec_quoting(task, item))
        if keys:
            by.setdefault(keys, []).append(item_sentences(item)[0] if item_sentences(item) else item)
    return [items for items in by.values() if len(items) > 1]


def _spec_line(sentence):
    return (f"the request states a behaviour that no criterion quotes: \"{_clip(sentence, 120)}\". Add a criterion "
            "(agent-proposed is fine) whose text holds this sentence, with a check that tests it; if the human dropped "
            "it, record their words with `herd note --human-change \"<their words, quoting it>\"`")


def _spec_shared_line(items):
    return ("the request's stated behaviours " + "; ".join(f"\"{_clip(x, 60)}\"" for x in items) + " are quoted by "
            "criteria that run the same checks: give each its own check (a test class or test name) that tests it")


def _uncovered_line(item):
    return (f"the request lists a success criterion that no human criterion quotes: \"{_clip(item, 120)}\". Add a "
            "human criterion whose text holds this sentence, with its own check that proves it; if the human dropped "
            "or reworded it, record their words with `herd note --human-change \"<their words, quoting it>\"`")


RUN_NOISE = re.compile(r"-q+|-v+|--quiet|--verbose|-b|--buffer|-f|--failfast|-x|--exitfirst|--locals|--tb=\S*"
                       r"|--color=\S*")  # output and stop-early flags: they select no other tests


def _run_tokens(cmd):
    """The words of a check that decide what it runs: output flags, `cd .`, `true` and `:` dropped, `python3.12` read
    as `python`, and a test file path (`pkg/test_x.py::TestA`) read as its module name (`pkg.test_x.TestA`)."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = cmd.split()
    out, skip = [], False
    for i, w in enumerate(words):
        if skip:
            skip = False
            continue
        if w == "cd" and i + 1 < len(words) and os.path.normpath(words[i + 1]) == ".":
            skip = True
            continue
        if w in ("&&", ";", "true", ":") or RUN_NOISE.fullmatch(w):
            continue
        w = re.sub(r"^(python)3?(\.\d+)?$", r"\1", " ".join(w.split()))
        m = re.fullmatch(r"(?:\./)?([\w/.-]+?)\.py((?:::[\w\[\]-]+)*)", w)
        if m and "/" in m.group(1):
            w = m.group(1).replace("/", ".") + m.group(2).replace("::", ".")
        out.append(w)
    return out


def _check_key(cmd):
    """Two checks with the same key run the same tests (spacing, flag order, output flags and path form ignored)."""
    return tuple(sorted(_run_tokens(cmd)))


def narrows(old, new):
    """True when check `new` runs a part of what `old` runs: each word of `old` is kept or replaced by narrower
    targets under it (`tests.test_x` by `tests.test_x.TestC1`), and `new` adds nothing else but `-k <pattern>`."""
    o, n = _run_tokens(old), _run_tokens(new)
    if not o or o == n:
        return False
    extra = [w for w in n if w not in o]
    rest = [w for i, w in enumerate(extra) if not (w == "-k" or (i and extra[i - 1] == "-k"))]
    under = all(any(w.startswith(t + ".") and not t.startswith("-") for t in o) for w in rest)
    return under and all(t in n or any(w.startswith(t + ".") for w in n) for t in o)


def _k_split(tokens):
    """(words, terms) of a check's run tokens: terms are those of its one `-k a and not b` pattern, [] with no -k,
    None when the pattern is not such a plain list (`or`, brackets) or there are several."""
    at = [i for i, w in enumerate(tokens) if w == "-k"]
    if not at:
        return tokens, []
    pattern = tokens[at[0] + 1] if len(at) == 1 and at[0] + 1 < len(tokens) else ""
    if not re.fullmatch(r"(?:not )?\w+(?: and (?:not )?\w+)*", pattern) or re.search(r"\bor\b", pattern):
        return tokens, None
    return tokens[:at[0]] + tokens[at[0] + 2:], pattern.split(" and ")


def narrows_k(old, new):
    """`narrows` for a frozen check that already picks its tests with `-k <pattern>` (sphinx-8595): `new` names tests
    whose own name holds the pattern (`::test_empty_all` for `-k empty_all`), or its pattern keeps
    every term of the old one, or a longer one. Every other word is kept, so `new` runs a part of what `old` runs."""
    (o, was), (n, terms) = _k_split(_run_tokens(old)), _k_split(_run_tokens(new))
    if not was or terms is None or _check_key(old) == _check_key(new):
        return False
    extra = [w for w in n if w not in o]
    if not all(w in n or any(x.startswith(w + ".") for x in extra) for w in o) or any(
            not any(x.startswith(w + ".") and not w.startswith("-") for w in o) for x in extra):
        return False
    names = [x.rsplit(".", 1)[-1] for x in extra]
    if terms:
        return all(t in terms or (not t.startswith("not ") and any(t in x for x in terms if not x.startswith("not ")))
                   for t in was)
    return bool(names) and all((t[4:] not in x) if t.startswith("not ") else (t in x) for t in was for x in names)


def narrowed_ok(frozen_check, check, criteria):
    """Whether a human criterion that shared its frozen check may run `check` now: a part of the frozen one. When the
    frozen check picks its tests by a `-k` pattern, some criterion must still run it whole, so nothing it proved is
    lost in the split."""
    return narrows(frozen_check, check) or (narrows_k(frozen_check, check) and any(
        isinstance(c.get("check"), str) and _check_key(c["check"]) == _check_key(frozen_check) for c in criteria))


def shared_human_checks(criteria):
    """Groups of ids of `human` criteria whose checks run the same tests (_check_key), in order. One command for
    several criteria cannot show which of them holds: a module-wide check passes on the agent's reading of each."""
    by = {}
    for c in criteria:
        check = c.get("check")
        if c.get("source") == "human" and isinstance(check, str) and check.strip():
            by.setdefault(_check_key(check), []).append(str(c.get("id", "?")))
    return [ids for ids in by.values() if len(ids) > 1]


def _shared_line(ids):
    return (f"human criteria {', '.join(ids)} share one check: give each its own check that tests that criterion alone "
            "(a test class or test name, such as `python3 -m unittest tests.test_x.TestC1`); a narrower part of the "
            "human's command is fine, also after the first verify, and the whole command can stay as an "
            "agent-proposed criterion. Output flags, `cd .` or a file path for the module name do not make it another check")


NO_HUMAN = ("no human criterion: quote the request's words for the behaviour it asks for in at least one criterion "
            "with source = \"human\", each with its own check")


def check_warnings(task, request=None, notes=()):
    """Advisory only: checks that cannot show the criterion holds (a denylist with known gaps),
    and human criteria that are not a verbatim quote of the human's request."""
    out = []
    if request is None:
        if any(c.get("source") == "human" for c in task.get("criteria", [])):
            out.append("no request recorded (`herd init ... --request`): cannot confirm human criteria are verbatim")
    else:
        for cid in human_unquoted(task, request, notes):
            out.append(f"{cid}: human criterion is not a verbatim quote of the request, so `herd done` refuses; quote "
                       "the human's words and put your own scenario in a separate agent-proposed criterion")
        out += [_uncovered_line(item) + ", or `herd done` refuses" for item in request_uncovered(task, request, notes)]
        out += [_spec_line(x) + ", or `herd done` refuses" for x in request_spec_uncovered(task, request, notes)]
        out += [_spec_shared_line(x) + ", or `herd done` refuses" for x in request_spec_shared(task, request)]
        if (task.get("route") not in LIGHT_ROUTES and not any(c.get("source") == "human" for c in task.get("criteria", []))
                and not any(n.get("kind") == "human-change" for n in notes)):
            out.append(NO_HUMAN + ", or `herd done` refuses")
    out += [_shared_line(ids) + ", or `herd done` refuses" for ids in shared_human_checks(task.get("criteria", []))]
    for c in task.get("criteria", []):
        check = c.get("check")
        if isinstance(check, str) and check.strip() and vacuous(check):
            out.append(f"{c.get('id', '?')}: check `{check.strip()}` does not run project code, so it proves little")
    return out


def length_warnings(task):
    """Advisory: long criterion and coverage texts cost tokens on every read and hide the point."""
    out = []
    for c in task.get("criteria", []):
        cid = c.get("id", "?")
        if len(str(c.get("text", "")).split()) > MAX_TEXT_WORDS and c.get("source") != "human":
            out.append(f"{cid}: criterion text over {MAX_TEXT_WORDS} words; keep one testable sentence")
        if len(str(c.get("coverage", "")).split()) > MAX_COVERAGE_WORDS:
            out.append(f"{cid}: coverage over {MAX_COVERAGE_WORDS} words; name what the check proves and misses, briefly")
    return out


def _readings(x):
    """The `readings` of one input: its list items, never read for wording (anything but a list counts as none)."""
    r = x.get("readings")
    return [str(i).strip() for i in r] if isinstance(r, list) else []


def inputs_line(inputs):
    """`Inputs: <as the human described it> -> <as the program receives it>`, for the human to compare."""
    return "Inputs (as you described them -> as the program receives them): " + "; ".join(
        f"{str(x.get('human', '?')).strip()} -> {str(x.get('program', '?')).strip()}"
        + (f" (readings: {'; '.join(_readings(x))})" if _readings(x) else "") for x in inputs if isinstance(x, dict))


INPUTS_TABLE = ('`[[inputs]]`, `human = "<the input as the human described it>"`, `program = "<the input as the '
                'program receives it>"`, one line each, one table per input')


def input_warnings(task):
    """Each input of a standard task as the human described it and as the program receives it, by structure only.
    A warning at every risk: `herd done` does not refuse on it."""
    ins = task.get("inputs")
    if task.get("route", "standard") in LIGHT_ROUTES:
        return []
    out = [f"{c.get('id', '?')} has an `inputs` key inside its [[criteria]] table: inputs belong at the top level "
           f"of task.toml as {INPUTS_TABLE}, not inside [[criteria]]: move them there"
           for c in task.get("criteria", []) if isinstance(c, dict) and "inputs" in c]
    if ins is None:
        return out + [f"no `inputs`: add to task.toml, at the top level, {INPUTS_TABLE} (or `inputs = []` before "
                      "the first table if it takes none), so a step the caller must do first is seen before building"]
    if not isinstance(ins, list):
        return out + [f"`inputs` must be a list of tables: write {INPUTS_TABLE}"]
    bad = [i for i, x in enumerate(ins, 1) if not (isinstance(x, dict) and str(x.get("human", "")).strip()
                                                    and str(x.get("program", "")).strip())]
    out += [f"inputs #{i}: give `human` (the input as the human described it) and `program` (as the program "
            "receives it)" for i in bad]
    return out + [f"inputs #{i}: `readings` needs at least 2 items, the ways a person could read the human's words "
                  f"for it, such as `readings = [\"<a quote of the request>\", \"<another>\"]`" for i, x in enumerate(ins, 1)
                  if i - 1 not in [b - 1 for b in bad] and len(_readings(x)) < 2]


def reading_quote_warnings(task, request):
    """Inputs of a standard task whose first reading is not the human's words, by the human criteria's quote rule.
    Refused by `herd check` at medium and high risk, a warning at low risk; `herd done` does not refuse on it. None if no request."""
    ins = task.get("inputs")
    if request is None or task.get("route", "standard") in LIGHT_ROUTES or not isinstance(ins, list):
        return []
    return [f"inputs #{i}: `readings[0]` is not a verbatim quote of the request: put the human's own words for this "
            "input first, copied from the request" for i, x in enumerate(ins, 1)
            if isinstance(x, dict) and not any(_quotes(r, request) for r in _readings(x)[:1])]


def _check_command(root, slug):
    """`herd check`: exit 1 for an invalid task.toml, or an unquoted first reading at medium or high risk."""
    task = load_task(root, slug)
    errs = validate_task(task)
    d = _dir(root, slug)
    request = (d / "request.md").read_text() if (d / "request.md").exists() else None
    quotes, refused = reading_quote_warnings(task, request), False
    if quotes:  # the risk as `herd verify` sees it: stored at init, raised by the files changed since
        start, snap = _state(d / "start.json", {}), git_state(root, fresh=True)
        changed = changed_since(root, start.get("head"), snap)
        changed = changed if changed is not None else changed_since(root, "HEAD", snap)
        refused = full_rules({"route": task.get("route", "standard"), "risk": risk_of(root, start, changed)})
    for line in errs or ([] if refused else ["ok"]):
        print(line)
    for w in quotes if refused else []:
        print(f"error: {w}", file=sys.stderr)
    for w in (check_warnings(task, request, load_notes(root, slug)) + coverage_warnings(task) + length_warnings(task)
              + ([] if refused else quotes)):
        print(f"warning: {w}")
    return 1 if errs or refused else 0


def unlogged_attacks(root, slug):
    """The messages of the standard attacks with no tried note that has a command, --covered-by or `n/a:`."""
    logged = {n.get("attack") for n in load_notes(root, slug) if n["kind"] == "tried"
              and (n.get("check") or n.get("covered_by") or n["text"].strip().lower().startswith("n/a:"))}
    return [msg for name, msg in FIRST_VERIFY_ATTACKS if name not in logged]


def first_verify_programs(root, slug, task):
    """The program runs `herd done` would ask of the other-reading note (missing_programs), read from the notes
    before the first verify: once it runs, the other-reading note and the owned cases are frozen, and an --example
    or --cases added later is a change that needs a human (0.24.14). Nothing is run here."""
    latest = {}
    for n in load_notes(root, slug):
        if n["kind"] == "tried" and n.get("attack"):
            latest[n["attack"]] = n
    attacks = [{"attack": name, "covered_by": n.get("covered_by"), "cases": n.get("cases"),
                "status": "na" if n["text"].strip().lower().startswith("n/a:") else "logged",
                **{k: n[k] for k in (*PROGRAM_FLAGS, "expect") if n.get(k)}} for name, n in latest.items()]
    start = _state(_dir(root, slug) / "start.json", {}) or {}
    return [p for p in missing_programs({"route": task.get("route", "standard"), "risk": risk_of(root, start, None),
                                         "owned": _owned_marked(root, slug, task), "attacks": attacks})
            if p.startswith(("other-reading has no --example", "other-reading has no --cases"))]  # frozen at the first verify; the other attacks' runs can come later


def late_attacks(root, slug, red):
    """Attacks first logged after the first verify (by note order, not by time): they did not shape the design."""
    if not red or not isinstance(red.get("notes"), int):
        return []
    notes = load_notes(root, slug)
    out = []
    for name, _ in FIRST_VERIFY_ATTACKS:
        i = next((i for i, n in enumerate(notes) if n["kind"] == "tried" and n.get("attack") == name), None)
        if i is not None and i >= red["notes"]:
            out.append(f"{name} attack was logged after the first verify, so it did not shape the design: "
                       "log it before building")
    return out


def coverage_warnings(task):
    """Advisory: say what a human criterion's check does not cover, and when the claim may fail."""
    out = []
    for c in task.get("criteria", []):
        if c.get("source") != "human":
            continue
        cid, cov = c.get("id", "?"), str(c.get("coverage", "")).strip()
        if not cov:
            out.append(f"{cid}: human criterion has no `coverage`: say what its check proves "
                       "and what it does not (every word of the criterion, such as `many` or `step by step`)")
            continue
        q, sc = QUANT.search(str(c.get("text", ""))), SCALE.search(str(c.get("text", "")))
        if q and not VARIES.search(cov):
            out.append(f"{cid}: human criterion says '{q.group(0)}' but its `coverage` does not say what varies "
                       "(generated inputs, seeds, families, sizes)")
        u = UNIVERSAL.search(str(c.get("text", "")))
        if u and VARIES.search(cov) and not RANDOM.search(cov):  # shapes the agent designs share the code's blind spots
            out.append(f"{cid}: human criterion says '{u.group(0)}' but its `coverage` names no random inputs "
                       "(random, seeded or fuzzed cases the agent did not design)")
        if sc and not SCALED.search(cov):
            out.append(f"{cid}: human criterion says '{sc.group(0)}' but its `coverage` has no scale statement "
                       "(largest size tried, time limit)")
    claims, hits = narrowing(task.get("criteria", []), task.get("known_limits"))
    if hits:
        out.append(f"{', '.join(claims)}, but {len(hits)} known limit{'s' if len(hits) > 1 else ''} narrow"
                   f"{'' if len(hits) > 1 else 's'} it (\"{hits[0]}\"): test the claim under each limit, or lift it; "
                   "each is shown to the human as not proven")
    if task.get("route", "standard") not in LIGHT_ROUTES and not str(task.get("known_limits", "")).strip():
        out.append("no `known_limits`: say under what conditions the claim may fail or has not been shown")
    return out


# ---- evidence -------------------------------------------------------------

PREINIT_MAX_AGE = 600  # seconds: the hook runs right before `herd init`; an older record is another run's
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def _preinit_path(root, slug, *, codex=False):
    """The hook's transient record for one task."""
    if not SLUG.fullmatch(slug):
        return None
    if codex:
        # Codex workspace-write lets the hook write Git metadata, but init cannot remove it.
        return Path(root) / ".herd" / "preinit" / f"{slug}.json"
    common = _git(root, "rev-parse", "--git-common-dir").decode().strip()
    return (Path(root) / common).resolve() / f"herd-preinit-{slug}.json" if common else None


def _init_target(command, cwd):
    """(folder, slug) when a Bash command runs `herd.py init <slug>`, else None. Follows `cd` along the chain and
    skips the options that take a value (`--quick "<check>"`)."""
    try:
        segments = _segments(command)
    except (ValueError, RecursionError):
        return None
    where = Path(cwd)
    for words in segments:
        if Path(words[0]).name in ("cd", "pushd") and len(words) > 1:
            where = (where / os.path.expanduser(words[-1])).resolve()
            continue
        for i, w in enumerate(words[:-2]):
            if w.endswith("herd.py") and words[i + 1] == "init":
                rest, slug = iter(words[i + 2:]), ""
                for x in rest:
                    if x in ("--quick", "--fix", "--request", "--branch"):
                        next(rest, None)
                    elif not x.startswith("-"):
                        slug = x
                        break
                return (where, slug) if SLUG.fullmatch(slug) else None
    return None


def _edited_files(log):
    """Absolute paths the session (and its subagents) edited with Edit, Write, MultiEdit or NotebookEdit."""
    logs = [log] + sorted((log.parent / log.stem / "subagents").glob("*.jsonl"))
    files = set()
    for f in logs:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                content = json.loads(line).get("message", {}).get("content", [])
            except (ValueError, AttributeError):
                continue
            for c in content if isinstance(content, list) else []:
                inp = c.get("input") if isinstance(c, dict) and c.get("type") == "tool_use" else None
                if isinstance(inp, dict) and c.get("name") in EDIT_TOOLS:
                    path = inp.get("file_path") or inp.get("notebook_path")
                    if isinstance(path, str) and path:
                        files.add(path)
    return files


def _codex_edited_files(log):
    """Patch targets from Codex rollout entries before herd init."""
    files = set()
    with log.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            payload = entry.get("payload") if isinstance(entry, dict) else None
            if (isinstance(payload, dict) and entry.get("type") == "response_item"
                    and payload.get("type") == "custom_tool_call" and payload.get("name") == "apply_patch"
                    and isinstance(payload.get("input"), str)):
                files.update(_patch_targets(payload["input"]))
    return files


def preinit(hook):
    """PreToolUse hook on Bash. Before a herd command it records which session log is this checkout's. Right before `herd init <slug>`, record the files this session (and its subagents)
    edited, from the session log, so red first counts them as the agent's even if they are uncommitted at init.
    The record is per task and always written, so another task's init never reads it. Never blocks, prints
    nothing; other commands return at once. ponytail: edits made through Bash (sed, cat >) are not seen."""
    if not isinstance(hook, dict):
        return
    cwd = Path(str(hook.get("cwd") or "."))
    command = str((hook.get("tool_input") or {}).get("command", ""))
    codex = os.environ.get("HERD_HOST") == "codex"
    if not codex:
        _see_session(command, cwd, hook.get("transcript_path"))
    target = _init_target(command, cwd)
    if not target:
        return
    where, slug = target
    log = Path(str(hook.get("transcript_path") or ""))
    files = set()
    if log.is_file():
        files = _codex_edited_files(log) if codex else _edited_files(log)
    record = _preinit_path(find_root(where) if codex else where, slug, codex=codex)
    if record:
        if codex:
            record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"at": datetime.now(timezone.utc).timestamp(),
                                      "codex_session": hook.get("session_id") if codex else None,
                                      "files": sorted(str((cwd / f).resolve()) for f in files)}))


def _take_preinit(root, target, changed, owner):
    """The hook's record for this task, consumed: the changed paths, relative to root, the session edited before
    init."""
    if not target or not target.exists():
        return []
    rec = _state(target, {})
    target.unlink(missing_ok=True)
    try:
        if datetime.now(timezone.utc).timestamp() - float(rec.get("at") or 0) > PREINIT_MAX_AGE:
            return []
        session = rec.get("codex_session")
        if isinstance(session, str) and session.strip():
            owner["codex_session"] = session
        base = Path(root).resolve()
        edited = {str(Path(f).relative_to(base)) for f in rec.get("files") or []
                  if isinstance(f, str) and Path(f).is_relative_to(base)}
    except (TypeError, ValueError):  # a hand-edited record never stops `herd init`
        return []
    return sorted(f for f in changed if f in edited)


def _git(root, *args):
    p = subprocess.run(["git", *args], cwd=root, capture_output=True)
    return p.stdout if p.returncode == 0 else b""


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_once = None  # {root: state} while one command reads git state once (see git_state_once)


def _prefix(root):
    """The folder of root inside its work tree ("" at the top, else "pkg/"), the way `git status` names paths."""
    root = Path(root).resolve()
    if not (os.environ.get("GIT_DIR") or os.environ.get("GIT_WORK_TREE")):
        for d in (root, *root.parents):
            if (d / ".git").exists():
                rel = root.relative_to(d).as_posix()
                return "" if rel == "." else rel + "/"
    return _git(root, "rev-parse", "--show-prefix").decode().strip()


def _read_status(root):
    """Git state from one `git status --porcelain=v2 --branch -z --untracked-files=all` call (this checkout's work
    only, never .herd/): {"oid": HEAD or None, "branch": name, "entries": [(xy, mH, mW, hH, path, from_path)],
    "diffs": {}}. Paths are relative to root. None when git cannot answer (not a repository)."""
    out = _git(root, "status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all", "--", *OWN_FILES)
    if not out:  # even a clean repository prints its branch lines
        return None
    prefix, items = _prefix(root), out.decode(errors="surrogateescape").split("\0")
    snap, i = {"oid": None, "branch": "", "entries": [], "diffs": {}}, 0
    while i < len(items):
        item, i = items[i], i + 1
        if item.startswith("# branch.oid "):
            snap["oid"] = None if item.endswith("(initial)") else item[13:]
            continue
        elif item.startswith("# branch.head "):
            snap["branch"] = item[14:]
            continue
        elif item[:2] in ("1 ", "2 ", "u "):
            f = item.split(" ", {"1": 8, "2": 9, "u": 10}[item[0]])
            orig = None
            if item[0] == "2":
                orig, i = items[i], i + 1
            e = ((f[1], f[3], f[5], f[6], f[8], orig) if item[0] == "1" else (f[1], f[3], f[5], f[6], f[9], orig)
                 if item[0] == "2" else (f[1], f[3], f[6], None, f[10], None))  # unmerged: always counts as changed
        elif item.startswith("? "):
            e = ("??", None, None, None, item[2:], None)
        else:
            continue
        snap["entries"].append(tuple(x[len(prefix):] if k >= 4 and x and x.startswith(prefix) else x
                                     for k, x in enumerate(e)))
    return snap


def git_state(root, fresh=False):
    """The git state of root, read with one `git status` call. Inside git_state_once the first read is kept for the
    rest of the command; fresh=True reads again (after checks changed files)."""
    key = str(root)
    if _once is not None and not fresh and key in _once:
        return _once[key]
    snap = _read_status(root)
    if _once is not None:
        _once[key] = snap
    return snap


@contextlib.contextmanager
def git_state_once():
    global _once
    saved, _once = _once, {}
    try:
        yield
    finally:
        _once = saved


def _differs(root, entry):
    """Whether a status entry's working file differs from HEAD (a change staged and then undone does not)."""
    _xy, mH, mW, hH, path, orig = entry
    if hH is None or orig:  # unmerged, or renamed: HEAD's blob is the old path's
        return True
    p = Path(root) / path
    try:
        data = os.readlink(p).encode() if p.is_symlink() else p.read_bytes()
    except OSError:
        return True  # deleted, or a submodule folder
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != hH or mW != mH


def _since(root, base, snap):
    """Paths (relative to root, deleted ones included) that differ from commit or tree `base`, tracked or new;
    None when that cannot be told. A diff against another commit than HEAD is the one thing status cannot answer."""
    if not base or snap is None:
        return None
    base = snap["oid"] if base == "HEAD" else base
    if base is not None and base == snap["oid"]:
        names = {x for e in snap["entries"] if _differs(root, e) for x in (e[4], e[5]) if x}
    else:
        if base not in snap["diffs"]:
            p = subprocess.run(["git", "diff", "-z", "--name-only", "--relative", "--no-renames", base or EMPTY_TREE],
                               cwd=root, capture_output=True)
            snap["diffs"][base] = None if p.returncode else set(p.stdout.decode(errors="surrogateescape").split("\0"))  # -z: names are never quoted
        if snap["diffs"][base] is None:
            return None
        names = snap["diffs"][base] | {e[4] for e in snap["entries"] if e[0] == "??"}
    return sorted(x for x in names if x and not x.startswith(".herd/"))


def _file_bytes(root, name):
    """Mode and content of a working file, or a marker when it is gone. A folder (a submodule or a nested repository,
    which git status lists as one entry) counts by its own fingerprint, so an edit inside it is seen."""
    try:
        p = Path(root) / name
        if p.is_dir() and not p.is_symlink():
            return b"dir\0" + fingerprint(p).encode()
        st = p.lstat()
        return b"%o\0" % (st.st_mode & 0o111) + (os.readlink(p).encode() if p.is_symlink() else p.read_bytes())
    except OSError:
        return b"gone"


def fingerprint(root, snap=False):
    """Hash of HEAD and of every file that differs from it, tracked or new, ignoring .herd/. Outside git: of every
    file under root, but .herd/, .git/ and build caches (BUILT_DIRS)."""
    snap = git_state(root) if snap is False else snap
    h = hashlib.sha1()
    if snap is None:
        for cur, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in BUILT_DIRS | {".herd", ".git"})
            for f in sorted(files):
                rel = os.path.relpath(os.path.join(cur, f), root)
                h.update(b"\0" + rel.encode(errors="surrogateescape") + b"\0" + _file_bytes(root, rel))
        return h.hexdigest()
    h.update((snap["oid"] or "none").encode())
    for e in sorted(snap["entries"], key=lambda e: e[4]):
        if _differs(root, e):
            h.update(b"\0" + e[4].encode(errors="surrogateescape") + b"\0" + (e[2] or "").encode()
                     + _file_bytes(root, e[4]))
    return h.hexdigest()


def content_id(root, base=None, snap=False):
    """Hash of the work done since commit `base` (the task's start commit): every file that differs from it, with
    its content. The same before and after a commit, since a commit moves HEAD but not the files. None outside git."""
    snap = git_state(root) if snap is False else snap
    if snap is None:
        return None
    names = _since(root, base, snap)
    if names is None:  # a start commit that is gone: everything counts
        names = _since(root, EMPTY_TREE, snap)
    h = hashlib.sha1()
    for n in names or []:
        h.update(b"\0" + n.encode(errors="surrogateescape") + b"\0" + _file_bytes(root, n))
    return h.hexdigest()


def task_content(root, slug, snap=False):
    """The content id of this task's work, taken against the task's start commit as `herd verify` takes it."""
    try:
        start = json.loads((_dir(root, slug) / "start.json").read_text())
    except (OSError, ValueError):
        start = {}
    return content_id(root, start.get("head") if isinstance(start, dict) else None, snap)


def _task_sha(root, slug):
    return hashlib.sha1((_dir(root, slug) / "task.toml").read_bytes()).hexdigest()


def _state(path, default):
    """One of Herd's own small JSON state files; a missing or corrupt one counts as `default`, never an error."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return default
    return data if isinstance(data, dict if default is None else type(default)) else default


def _file_sha(root, path):
    try:
        return hashlib.sha1((Path(root) / path).read_bytes()).hexdigest()
    except OSError:
        return None


def _stash_shas(root):
    return [s.split("\t", 1)[0] for s in _git(root, "stash", "list", "--format=%H%x09%gs").decode().splitlines()]


def _stashed_since(root, before, snap=None):
    """Stash entries made on this branch since `herd init` (before: the stash ids then): a way to hide code
    from the red run. The stash list is shared by all worktrees; a branch is checked out in only one."""
    if before is None:
        return []
    branch = snap["branch"] if snap else _branch(root)  # status names it; "(detached)" there, "HEAD" from rev-parse
    branch = "(no branch)" if branch in ("", "HEAD", "(detached)") else branch
    subject = re.compile(r"(WIP on|On) " + re.escape(branch) + ":")
    return [s.split("\t", 1)[1] for s in _git(root, "stash", "list", "--format=%H%x09%gs").decode().splitlines()
            if "\t" in s and s.split("\t", 1)[0] not in before and subject.match(s.split("\t", 1)[1])]


BUILT_EXT = (".pyc", ".pyo", ".class", ".o", ".so", ".dylib", ".dll", ".exe", ".log")
BUILT_DIRS = {"__pycache__", "node_modules", ".pytest_cache", ".mypy_cache", ".ruff_cache"}  # never source code;
# build/, dist/ and target/ can be (cmd/dist/main.go), and real build output is normally gitignored


def uncommitted(snap):
    """True when the checkout has work to commit: a change other than untracked build output (issue #366)."""
    return bool(snap and any(e[0] != "??" or not (e[4].lower().endswith(BUILT_EXT) or BUILT_DIRS & set(Path(e[4]).parts))
                             for e in snap["entries"]))


def is_code(path, root=None):
    """A changed path that counts as code for red first: not Herd's own state, docs, config, tests or build
    output; a file without an extension only with a shebang."""
    parts = Path(path).parts
    if not parts or parts[0] == ".herd" or path.lower().endswith(DOC_EXT + BUILT_EXT) or BUILT_DIRS & set(parts):
        return False  # Herd's state, docs, config, and what running the code leaves behind
    name = parts[-1]
    if name.startswith(".") or TEST_DIRS & {s.lower() for s in parts[:-1]}:  # .gitignore; anything under a tests directory
        return False
    if "." not in name:  # README, LICENSE, Makefile are not code; an executable script with a shebang is
        try:
            return root is not None and (Path(root) / path).read_bytes()[:2] == b"#!"
        except OSError:
            return False
    return not (TEST_DIRS & {s.lower() for s in parts[:-1]} or TEST_FILE.match(name))


def changed_since(root, head, snap=False):
    """Paths (relative to root) changed since commit head, tracked or new; None when that cannot be told."""
    names = _since(root, head, git_state(root) if snap is False else snap)
    return None if names is None else [x for x in names if os.path.lexists(Path(root) / x)]


def task_changes(root, start, changed):
    """The changed paths that are the task's: a file already dirty at `herd init` counts once it changes again.
    None when the changes cannot be told (no commit at init)."""
    pre = start.get("dirty") or {}
    pre = pre if isinstance(pre, dict) else {}
    return None if changed is None else [f for f in changed
                                         if f not in pre or (pre[f] is not None and pre[f] != _file_sha(root, f))]


# Generated assets should not make a small source fix exceed the fix-route limit (issue #349).
FIX_NONCODE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf",
                   ".webp", ".bmp", ".ico", ".tif", ".tiff", ".avif")
FIX_DOC_DATA_EXT = (".csv", ".tsv", ".xml", ".html", ".htm", ".css")  # data files that count only outside docs/


def is_fix_code(path, root):
    """Code for the fix-route limit: is_code() without images, binary files and data files under docs/.
    Narrower than is_code(), whose red-first meaning stays. Source code under docs/ still counts, and a
    file that cannot be read counts, so the limit fails closed."""
    if not is_code(path, root):
        return False
    parts = Path(path).parts
    ext = Path(path).suffix.lower()
    if ext in FIX_NONCODE_EXT or (parts[0].lower() == "docs" and ext in FIX_DOC_DATA_EXT):
        return False
    try:
        with (Path(root) / path).open("rb") as stream:
            return b"\x00" not in stream.read(8192)
    except OSError:
        return True


def fix_size(root, start, mine):
    """Code files (is_fix_code) and added lines since `herd init`, by git; an untracked code file counts its
    lines. None when `mine` is None (no commit at init). Never low: a file dirty at init that changes again counts all its lines."""
    if mine is None:
        return None
    code = [f for f in mine if is_fix_code(f, root)]
    added = {}
    for line in _git(root, "diff", "--numstat", start["head"], "--", *code).decode().splitlines() if code else []:
        n, _, path = line.split("\t", 2)
        added[path] = int(n) if n.isdigit() else 0

    def lines_of(f):
        try:
            return (Path(root) / f).read_bytes().count(b"\n")
        except OSError:
            return 0
    return {"files": len(code), "added": sum(added[f] if f in added else lines_of(f) for f in code)}


def _fix_limit_line(slug, size):
    return (f"fix route: {size['files']} code files, {size['added']} added lines (limit {FIX_LIMIT[0]} and "
            f"{FIX_LIMIT[1]}). Finish as a standard task: herd reopen --standard {slug}")


def _fix_over(size):
    return size is not None and (size["files"] > FIX_LIMIT[0] or size["added"] > FIX_LIMIT[1])


def _docs_code_globs(root):
    """herd.toml `[docs] code`: globs of docs files that are behaviour (prompts, skills). None when unreadable."""
    path = Path(root) / "herd.toml"
    try:
        cfg = tomllib.loads(path.read_text()).get("docs", {}) if path.exists() else {}
    except (OSError, tomllib.TOMLDecodeError):
        return None
    code = cfg.get("code", []) if isinstance(cfg, dict) else None
    return code if isinstance(code, list) and all(isinstance(g, str) for g in code) else None


def is_docs_file(path, globs):
    """A file a docs task may change: prose (.md, .markdown, .rst, .adoc) or an image, outside any dot-folder, not an
    agent instruction file (SKILL.md, CLAUDE.md, AGENTS.md, GEMINI.md) and matching no `[docs] code` glob. Paths only."""
    parts = Path(path).parts
    return (bool(parts) and path.lower().endswith(PROSE_EXT + DOCS_IMAGE_EXT)
            and not any(p.startswith(".") for p in parts) and parts[-1].lower() not in AGENT_FILES
            and not any(herd_triage.glob_match(path, g) for g in globs))


def docs_faults(root, start, mine):
    """The task's changed paths that a docs task may not change, sorted (empty when all are docs files). Deleted
    files count: `mine` drops them, so git's list of deleted paths since `herd init` is added. Fails closed:
    ["(unknown)"] when the changes cannot be told or herd.toml `[docs]` is unreadable."""
    globs = _docs_code_globs(root)
    if mine is None or globs is None or not start.get("head"):
        return ["(unknown)"]
    p = subprocess.run(["git", "diff", "-z", "--name-only", "--relative", "--no-renames", "--diff-filter=D",
                        start["head"]], cwd=root, capture_output=True)
    if p.returncode:
        return ["(unknown)"]
    gone = {x for x in p.stdout.decode(errors="surrogateescape").split("\0") if x}
    return sorted(x for x in set(mine) | gone if Path(x).parts[:1] != (".herd",) and not is_docs_file(x, globs))


def _docs_line(slug, faults):
    what = ("the changed files cannot be told (no commit at herd init, or herd.toml [docs] is unreadable)"
            if faults == ["(unknown)"] else "not docs files: " + ", ".join(faults[:5])
            + (f" and {len(faults) - 5} more" if len(faults) > 5 else ""))
    return (f"docs route: {what}. A docs task changes only documentation; to change code, finish it as a standard "
            f"task: herd reopen --standard {slug}")


def risk_of(root, start, changed):
    """Effective risk: the higher of the level stored at init and the level the changed files match."""
    toml_path = Path(root) / "herd.toml"
    try:
        rules, _ = herd_triage._rules_from(toml_path.read_text() if toml_path.exists() else "")
    except (OSError, ValueError, tomllib.TOMLDecodeError):  # unreadable rules fail closed
        return {"start": start.get("risk"), "changed": "high", "effective": "high", "rules": ["herd.toml unreadable"]}
    level, matched = "low", []
    if changed:
        found, matched, _src = herd_triage.floor(changed, {}, rules)
        level = found if matched else "low"
    begin = start.get("risk") if start.get("risk") in LEVELS else "medium"
    effective = max(begin, level, key=LEVELS.index)
    high = sorted(f for f in changed or [] if any(herd_triage.glob_match(f, g) for g in rules.get("high", [])))
    return {"start": begin, "changed": level, "effective": effective, "rules": matched} | (
        {"high_files": high} if high else {})


NOT_CHECKED = "whether it is worth building, UI and UX, maintainability, security"


def not_checked_line(ev):
    """Issue #426: what no check can show, for the human reviewer, with the changed files under `[floor] high` paths."""
    high = (ev.get("risk") or {}).get("high_files") or []
    more = f" and {len(high) - 10} more" if len(high) > 10 else ""
    return f"Not checked by Herd: {NOT_CHECKED}" + (
        f"; changed high-risk files to review: {', '.join(high[:10])}{more}" if high else "")


def _elapsed(began):
    """Seconds since a time.monotonic() reading, to 0.1 s."""
    return round(time.monotonic() - began, 1)


def _seconds(entry):
    """The recorded time of a check, or None: evidence from before 0.14.7 or hand-edited has no number."""
    s = entry.get("seconds")
    return s if type(s) in (int, float) else None


def slow_lines(ev):
    """One line per criterion or attack check that took longer than SLOW_S."""
    timed = [(r["id"], _seconds(r)) for r in ev["results"]]
    timed += [(f"attack {a['attack']}", _seconds(a)) for a in ev.get("attacks") or []]
    return [f"{name} took {s:.0f} s: every verify reruns it" for name, s in timed if s is not None and s > SLOW_S]


def run_check(root, check, timeout, full=False, env=None):
    """Exit code (None on timeout) and the output tail; with full=True, the whole output instead. The check runs in
    its own process group, so a timeout also stops what it started (no child keeps editing files after verify)."""
    p = subprocess.Popen(check, shell=True, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=os.name == "posix",
                         env=env)
    try:
        stdout, stderr = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        herd_regression.kill_group(p)
        p.wait()
        p.stdout.close()
        p.stderr.close()
        return None, f"timeout after {timeout}s"
    out = (stdout or "") + (stderr or "")
    return p.returncode, out if full else out[-TAIL_CHARS:]


def _program_fault(kind, p, expect=None):
    """Why a finished --refuses or --example run does not count, or None. expect is the --expect text."""
    code = p.returncode
    if kind == "example":
        if code != 0:
            return f"exit {code}, needs 0"
        if not p.stdout.strip():
            return "printed nothing on stdout"
        if not (expect or "").strip():
            return "no --expect text to compare stdout with"
        return None if expect.strip() in p.stdout else "stdout does not contain the expected text"
    if not 0 < code < 126:  # 126 and 127: the shell could not run it; above, or negative: a crash or a signal
        return f"exit {code}, needs 1 to 125"
    if not p.stderr.strip():
        return "no message on stderr"
    return "printed a Traceback" if "Traceback" in p.stdout + p.stderr else None


def vacuous_program(cmd):
    """VACUOUS for a --refuses or --example command, except one that pipes into a program (`echo x | prog`)."""
    if not vacuous(cmd):
        return False
    lex = shlex.shlex(cmd, posix=False, punctuation_chars=True)  # keeps quotes, so a quoted `|` is not a pipe
    try:
        return "|" not in list(lex)
    except ValueError:  # unbalanced quotes
        return True


def run_program(root, kind, cmd, timeout, expect=None):
    """Run a --refuses or --example command: (why it does not count or None, output tail)."""
    try:
        p = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, errors="replace",
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"timeout after {timeout}s", ""
    return _program_fault(kind, p, expect), (p.stdout + p.stderr)[-TAIL_CHARS:]


def _case_lines(text):
    """The lines a case compares: each stripped at both ends, trailing empty lines dropped."""
    rows = [r.strip() for r in text.splitlines()]
    while rows and rows[-1] == "":
        rows.pop()
    return rows


def _case_fault(stem, p, expected):
    """Why one case's run does not match its .out file, or None."""
    if p.returncode != 0:
        return f"case {stem}: exit {p.returncode}, needs 0"
    if not p.stdout.strip():
        return f"case {stem}: printed nothing on stdout"
    want, got = _case_lines(expected), _case_lines(p.stdout)
    if want == got:
        return None
    k = 0
    while k < min(len(want), len(got)) and want[k] == got[k]:
        k += 1
    x, y = (want + [""] * len(got))[k], (got + [""] * len(want))[k]
    return (f"case {stem}: expected {len(want)} lines, got {len(got)}; first difference at line {k + 1}: "
            f"expected '{x[:CASE_LINE_CHARS]}', got '{y[:CASE_LINE_CHARS]}'")


def _case_tail(stem, given, expected, got):
    """The input and both outputs of a failing case, each cut to CASE_TAIL_LINES lines."""
    def part(title, text):
        rows = text.splitlines()
        more = len(rows) - CASE_TAIL_LINES
        return [f"{title}:", *rows[:CASE_TAIL_LINES], *([f"... {more} more lines"] if more > 0 else [])]
    return "\n".join(part(f"case {stem}, input", given) + part("expected output", expected)
                     + part("printed output", got))


def run_cases(root, cmd, cases, timeout):
    """Run the --example command once per case (each `<name>.in` in the cases folder, by name), with {in} replaced
    by the case's path from the root, and compare its whole stdout with `<name>.out`. The note's timeout is the total:
    a later case that starts with under 1 s left times out. Returns (the first failing case's fault or None, its tail)."""
    folder = Path(root) / cases
    names = sorted(p.name for p in folder.iterdir() if p.is_file() and p.name.endswith(".in")) if folder.is_dir() else []
    if not names:
        return f"no case: {cases} holds no .in file", ""
    began = time.monotonic()
    for i, name in enumerate(names):
        stem, rel = name[:-3], f"{cases}/{name}"
        try:
            given = (folder / name).read_text(encoding="utf-8")
            expected = (folder / f"{stem}.out").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return f"case {stem}: {stem}.in or {stem}.out is missing or not UTF-8 text", ""
        left = timeout if i == 0 else timeout - (time.monotonic() - began)
        if left < 1:
            return f"case {stem}: timeout after {timeout}s", ""
        try:
            p = subprocess.run(cmd.replace("{in}", shlex.quote(rel)), shell=True, cwd=root, capture_output=True,
                               text=True, errors="replace", timeout=left)
        except subprocess.TimeoutExpired:
            return f"case {stem}: timeout after {timeout}s", ""
        why = _case_fault(stem, p, expected)
        if why:
            return why, _case_tail(stem, given, expected, p.stdout)
    return None, ""


def _owned_dir(root, slug):
    return _dir(root, slug) / "owned"


def owned_files(root, slug):
    """Every file under the task's owned folder: {path relative to owned/: sha1}. Empty when there is no folder."""
    base = _owned_dir(root, slug)
    if not base.is_dir():
        return {}
    rels = sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())
    return {rel: _file_sha(base, rel) for rel in rels}


def _cases_rel(root, slug, cases):
    """The --cases folder as a path from the project root, or ValueError: it must be a folder inside owned/ with
    at least one .in file, and each .in needs its UTF-8 .out file."""
    raw = Path(cases.strip()).expanduser()
    full = Path(os.path.realpath(raw if raw.is_absolute() else Path(root) / raw))
    owned = Path(os.path.realpath(_owned_dir(root, slug)))
    try:
        full.relative_to(owned)
    except ValueError:
        raise ValueError(f"--cases {cases.strip()}: the folder must be inside the task's owned folder, "
                         f"{_owned_dir(root, slug).relative_to(root).as_posix()}") from None
    if not full.is_dir():
        raise ValueError(f"--cases {cases.strip()}: no folder there (or a file): it needs at least one .in file")
    names = sorted(p.name for p in full.iterdir() if p.is_file() and p.name.endswith(".in"))
    if not names:
        raise ValueError(f"--cases {cases.strip()}: the folder holds no .in file")
    for name in names:
        for f in (name, f"{name[:-3]}.out"):
            if not (full / f).is_file():
                raise ValueError(f"--cases: {f} is missing: each .in needs its .out, the whole expected output")
            try:
                (full / f).read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                raise ValueError(f"--cases: {f} is not UTF-8 text") from None
    return full.relative_to(Path(os.path.realpath(root))).as_posix()


def _na_program(kind, attack, cmd):
    """`--refuses "n/a: <reason>"` on collision: no input can contradict itself, or the request says which wins."""
    return kind == "refuses" and attack == "collision" and cmd.strip().lower().startswith("n/a:")


def _run_programs(root, note, a, ran):
    """Run the note's --refuses or --example command and mark the attack entry `a` with the result."""
    for kind in PROGRAM_FLAGS:
        cmd = note.get(kind)
        if not cmd:
            continue
        if _na_program(kind, note.get("attack"), cmd):
            a[kind] = cmd  # stated, not run; the report shows it
            continue
        expect = note.get("expect") if kind == "example" else None
        cases = note.get("cases") if kind == "example" else None
        key = (kind, cmd, note.get("timeout_s", DEFAULT_TIMEOUT), expect, cases)
        if key not in ran:
            ran[key] = run_cases(root, cmd, cases, key[2]) if cases else run_program(root, kind, cmd, key[2], expect)
        why, out = ran[key]
        a[kind] = cmd
        if kind == "example":
            a["expect"], a["example_output"], a["cases"] = expect, out, cases
        a["vacuous"] = a.get("vacuous") or vacuous_program(cmd)
        if why:
            a["status"], a["output_tail"], a["zero_tests"] = "failing", out, False
            a["program_fault"], a[f"{kind}_fault"] = f"--{kind} {cmd}: {why}", why


def _covered(a, cid, results):
    """Give the attack entry `a` the result of criterion `cid` from this verify: its check is not run again."""
    r = results.get(cid)
    if r is None:
        a["status"], a["covered_by_fault"] = "failing", "no such criterion in task.toml"
        a["program_fault"] = f"--covered-by {cid}: {a['covered_by_fault']}"
        return
    a["status"] = "nocheck" if r["status"] == "unchecked" else r["status"]
    a["exit_code"], a["output_tail"], a["zero_tests"] = r["exit_code"], r["output_tail"], r["zero_tests"]
    a["vacuous"] = a["status"] == "passing" and vacuous(r["check"])


def _owned_fail(a, text):
    """The other-reading attack fails with an owned-cases fault: the freeze, or the reach check (G4)."""
    a["status"], a["owned_fault"], a["program_fault"] = "failing", text, text


def _mark_owned(attacks, text):
    """Fail the latest other-reading attack entry with the owned-cases fault `text`, when there is one."""
    last = [a for a in attacks if a["attack"] == "other-reading"]
    if text and last:
        _owned_fail(last[-1], text)


def run_attacks(root, notes, results):
    """Each standard-attack note's commands, run like criterion checks, once per verify. results is this verify's
    criterion results by id, for the notes with --covered-by."""
    attacks, ran = [], {}
    for n in notes:
        if n["kind"] != "tried" or not n.get("attack"):
            continue
        a = {"attack": n["attack"], "text": n["text"], "at": n["at"], "check": n.get("check"), "exit_code": None,
             "covered_by": n.get("covered_by"), "output_tail": "", "zero_tests": False, "cases": n.get("cases"),
             # no command counts only as a stated n/a, never by default (old notes, hand-edited logs)
             "status": "na" if n["text"].strip().lower().startswith("n/a:") else "nocheck"}
        if a["check"]:
            key = (a["check"], n.get("timeout_s", DEFAULT_TIMEOUT))
            if key not in ran:
                began = time.monotonic()
                ran[key] = run_check(root, a["check"], key[1], full=True)
                a["seconds"] = _elapsed(began)  # a command shared by several notes runs, and is timed, once
            a["exit_code"], out = ran[key]
            a["output_tail"] = out[-TAIL_CHARS:]
            a["status"] = "passing" if a["exit_code"] == 0 else "failing"
            a["zero_tests"] = a["status"] == "passing" and ran_zero_tests(out)
            a["vacuous"] = vacuous(a["check"])  # runs no project code: proves nothing
            _run_programs(root, n, a, ran)
        elif a["covered_by"] and a["attack"] in COVERABLE:
            _covered(a, a["covered_by"], results)
            _run_programs(root, n, a, ran)
        attacks.append(a)
    return attacks


def _owned_marked(root, slug, task):
    """The owned freeze applies to a standard route task that `herd init` marked (start.json "owned": 1)."""
    return task.get("route", "standard") not in LIGHT_ROUTES and _state(_dir(root, slug) / "start.json", {}).get("owned") == 1


def _latest_other_reading(notes):
    tried = [n for n in notes if n["kind"] == "tried" and n.get("attack") == "other-reading"]
    return tried[-1] if tried else None


def _frozen_note(n):
    return None if n is None else {k: v for k, v in n.items() if k not in ("at", "elapsed_s")}


def _owned_changes(notes):
    return sum(n["kind"] == "owned-changed" for n in notes)


def _write_owned(root, slug, notes):
    rec = {"files": owned_files(root, slug), "note": _frozen_note(_latest_other_reading(notes)),
           "changes": _owned_changes(notes)}
    (_dir(root, slug) / "owned.json").write_text(json.dumps(rec, indent=2) + "\n")


def _owned_ok(frozen):
    return isinstance(frozen, dict) and isinstance(frozen.get("files"), dict) and type(frozen.get("changes")) is int


def _owned_diff(frozen, files, note):
    """The first difference between the freeze and now, as the fault text, or None."""
    old = frozen["files"]
    for p in sorted(set(old) | set(files)):
        if p not in files:
            return f"owned file removed: {p}"
        if p not in old:
            return f"owned file added: {p}"
        if old[p] != files[p]:
            return f"owned file changed: {p}"
    was = frozen.get("note")
    if not isinstance(was, dict):  # no other-reading note at the freeze: a note logged later is the late-note rule's
        return None
    now = _frozen_note(note) or {}
    for key, flag in OWNED_NOTE_FIELDS:
        if was.get(key) != now.get(key):
            return (f"the other-reading note is frozen since the first herd verify: changed {flag}; if the change "
                    "is deliberate, say why with `herd note --owned-changed \"<why>\"`, then run `herd verify`")
    return None


def owned_step(root, slug, notes, on, first, full):
    """The owned folder's verdict for one verify: (fault or None, True when owned.json is lost). A full verify writes
    owned.json at the first verify (`first`: no red.json or evidence.json yet), and re-freezes once an owned-changed
    note is not yet used (D2). Otherwise the folder and the latest other-reading note are compared with the freeze."""
    if not on:
        return None, False
    path = _dir(root, slug) / "owned.json"
    if first and not path.exists():
        if full:
            _write_owned(root, slug, notes)
        return None, False
    frozen = _state(path, None)
    if not _owned_ok(frozen):  # missing or unreadable once the task has a verify: lost, never re-frozen
        return None, True
    if full and _owned_changes(notes) > frozen["changes"]:
        _write_owned(root, slug, notes)
        return None, False
    return _owned_diff(frozen, owned_files(root, slug), _latest_other_reading(notes)), False


def _case_names(root, notes):
    """The file names of the latest other-reading note's cases: each stem as <stem>.in and <stem>.out."""
    last = _latest_other_reading(notes)
    if not last or not last.get("cases"):
        return set()
    folder = Path(root) / last["cases"]
    names = set()
    if folder.is_dir():
        for p in folder.iterdir():
            if p.is_file() and p.name.endswith(".in"):
                names |= {p.name, f"{p.name[:-3]}.out"}
    return names


def _command_words(cmd):
    try:
        return shlex.split(cmd)
    except ValueError:  # unbalanced quotes: the words as the shell would split on spaces
        return cmd.split()


def _added_lines(root, head, rel, lines):
    """The 1-based numbers of the lines of rel that were added since head: all of them for a file git does not know."""
    if not _git(root, "ls-tree", "--name-only", head, "--", rel).strip():
        return list(range(1, len(lines) + 1))
    diff = _git(root, "diff", "-U0", head, "--", rel).decode("utf-8", "replace")
    added = set()
    for m in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", diff, re.M):
        added.update(range(int(m.group(1)), int(m.group(1)) + int(m.group(2) or 1)))
    return sorted(added)


def owned_reach(root, slug, notes, start, changed=None):
    """G4: the fault when a line added since the task start names the owned folder or a case file (in a text file
    outside .herd/ that is not prose), or the latest --example names a path under owned/ other than {in}; else None.
    Lines already there at `herd init` do not count."""
    head = start.get("head")
    if not head:
        return None
    here = f".herd/tasks/{slug}/owned"
    pattern = re.compile(r"(?<![\w.-])(?:" + "|".join(re.escape(x) for x in [here, *sorted(_case_names(root, notes))])
                         + r")(?![\w.-])")
    dirty = start.get("dirty") if isinstance(start.get("dirty"), dict) else {}
    for rel in sorted((changed_since(root, head) if changed is None else changed) or []):
        path = Path(root) / rel
        if rel.lower().endswith(OWNED_SKIP_SUFFIX) or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data or dirty.get(rel) == hashlib.sha1(data).hexdigest():  # binary, or unchanged since init
            continue
        lines = data.decode("utf-8", "replace").splitlines()
        hits = [n for n, line in enumerate(lines, 1) if pattern.search(line)]
        new = hits and set(_added_lines(root, head, rel, lines))  # git is asked only about a file with a match
        for n in hits:
            if n in new:
                return f"{rel}:{n} names the owned cases"
    last = _latest_other_reading(notes)
    base = os.path.realpath(_owned_dir(root, slug))
    for tok in _command_words((last or {}).get("example") or ""):
        real = os.path.realpath(Path(root) / tok) if tok != "{in}" else ""
        if real and (real == base or real.startswith(base + os.sep)):
            return f"--example names the owned cases: {tok}"
    return None


def _sha12(path):
    try:
        return hashlib.sha1(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return None


def owned_cases(root, notes):
    """The designer's cases for the report and the PR: [{name, in, out}] with each file's sha1 (12 hex digits), and
    the hand case (named hand, else the first by name) with its input and expected output, 20 lines each."""
    last = _latest_other_reading(notes)
    if not last or not last.get("cases") or not (Path(root) / last["cases"]).is_dir():
        return [], None
    folder = Path(root) / last["cases"]
    names = sorted(p.name[:-3] for p in folder.iterdir() if p.is_file() and p.name.endswith(".in"))
    if not names:
        return [], None
    cases = [{"name": s, "in": _sha12(folder / f"{s}.in"), "out": _sha12(folder / f"{s}.out")} for s in names]
    chosen = "hand" if "hand" in names else names[0]

    def head(path):
        try:
            return "\n".join(path.read_text(encoding="utf-8").splitlines()[:CASE_TAIL_LINES])
        except (OSError, UnicodeDecodeError):
            return "(unreadable)"
    return cases, {"name": chosen, "in": head(folder / f"{chosen}.in"), "out": head(folder / f"{chosen}.out")}


def _owned_now(root, slug, task, notes):
    """The owned-cases fault for `verify --only other-reading`: the freeze or the reach check, read only."""
    if not _owned_marked(root, slug, task):
        return None
    fault, _lost = owned_step(root, slug, notes, True, first=False, full=False)
    return fault or owned_reach(root, slug, notes, _state(_dir(root, slug) / "start.json", {}))


def verify_only(root, slug, only):
    """Run one criterion or attack check and report it: (passing, lines). Writes nothing under .herd/, so it
    never changes what `herd done` reads. Needs the red run, so red first still holds."""
    task = valid_task(root, slug)
    if not (_dir(root, slug) / "red.json").exists():
        return False, [f"no red run yet: run `herd verify` once first, then `herd verify --only {only}`"]
    crit = {c["id"]: c for c in task["criteria"]}
    tried = {n["attack"]: n for n in load_notes(root, slug) if n["kind"] == "tried" and n.get("attack") and (n.get("check") or n.get("covered_by"))}
    note = crit.get(only) or tried.get(only)  # for an attack, the latest note: a later one replaces an earlier one
    if note is None:
        return False, [f"no criterion or attack `{only}`: criteria {', '.join(crit) or 'none'}; "
                       f"attacks with a command {', '.join(tried) or 'none'}"]
    source = note
    if only not in crit and note.get("covered_by"):
        source = crit.get(note["covered_by"], {"check": ""})
    check, timeout = source["check"], source.get("timeout_s", DEFAULT_TIMEOUT)
    if not check.strip():
        return False, [f"{only} unchecked: it has no command"]
    began = time.monotonic()
    code, out = run_check(root, check, timeout, full=True)
    a = {"status": "passing" if code == 0 else "failing", "output_tail": out[-TAIL_CHARS:]}
    if only not in crit:
        _run_programs(root, note, a, {})
        if only == "other-reading":
            fault = _owned_now(root, slug, task, load_notes(root, slug))
            if fault:
                _owned_fail(a, fault)
    secs = f"{time.monotonic() - began:.0f} s"
    if a["status"] == "passing":
        return True, [f"{only} passing ({secs})" + (" (ran zero tests)" if ran_zero_tests(out) else "")]
    fault = [a["program_fault"]] if a.get("program_fault") else []
    return False, [f"{only} failing ({secs})", *fault, a["output_tail"].rstrip()]


def _attack_sig(notes):
    """Hash of the attack notes: one logged or changed after a verify makes its evidence stale (the stored attack
    results are those of the notes the verify ran)."""
    keep = [{k: v for k, v in n.items() if k not in ("at", "elapsed_s")} for n in notes
            if n.get("attack") or (n.get("kind") == "fixed" and n.get("check"))]  # issue #423: fixed with a test
    return hashlib.sha1(json.dumps(keep, sort_keys=True, default=str).encode()).hexdigest()


SCRATCH = re.compile(r"(^|/)(__pycache__|\.pytest_cache)/|\.pyc$|(^|/)\.coverage$")  # caches any test run rewrites


def _work_files(root, snap, outputs=()):
    """{path: sha1 of its bytes} for each file git status lists (changed against HEAD, or new), before the checks
    run, but the new files an earlier verify's checks wrote (`outputs`). None outside git."""
    if snap is None:
        return None
    return {e[4]: hashlib.sha1(_file_bytes(root, e[4])).hexdigest() for e in snap["entries"]
            if e[4] and not e[4].startswith(".herd/") and not SCRATCH.search(e[4]) and e[4] not in outputs}


def _changed_by_checks(root, before, snap):
    """Issue #413: files the checks and attacks changed while they ran: a listed file whose bytes changed or that is
    gone, and a tracked file that was clean before and is changed now. New untracked files (scratch output) are
    not counted. Then the evidence would describe work that is no longer there."""
    if before is None or snap is None:
        return []
    out = {p for p, sha in before.items() if hashlib.sha1(_file_bytes(root, p)).hexdigest() != sha}
    out |= {e[4] for e in snap["entries"] if e[4] and e[4] not in before and e[0] != "??"
            and not e[4].startswith(".herd/") and not SCRATCH.search(e[4])}
    return sorted(out)


SECRET_NAME = re.compile(r"(^|/)(\.env(\..*)?|id_rsa.*)$|\.(pem|key)$")  # never hashed into the evidence


def named_files(root, slug):
    """{path: sha1} of the files the criteria's checks name (`grep -q good out/result`), gitignored ones included:
    git status does not list an ignored deliverable, so a change to it after verify was unseen (issue #412). No
    secret files, nothing under .herd/ or .git/, at most 50."""
    try:
        checks = [c["check"] for c in load_task(root, slug).get("criteria", []) if isinstance(c, dict)
                  and isinstance(c.get("check"), str)]
    except STATE_ERRORS:
        return {}
    base, out = Path(os.path.realpath(root)), {}
    for check in checks:
        try:
            words = shlex.split(check)
        except ValueError:
            words = check.split()
        for w in words:
            w = w.lstrip("<>")
            if not w or w.startswith("-") or w in out or SECRET_NAME.search(w) or len(out) >= 50:
                continue
            try:  # a word such as `python3 -c "<long code>"` is no path: too long a name raises OSError
                p = Path(os.path.realpath(base / w))
                if not p.is_file():
                    continue
            except (OSError, ValueError):
                continue
            if p.is_relative_to(base) and not {".herd", ".git"} & set(p.relative_to(base).parts):
                out[w] = _file_sha(base, p.relative_to(base))
    return out


def _verify_inputs(root, slug, notes):
    """What a verify read besides the work and task.toml (those have their own hashes in the evidence): the attack
    notes, the human-change notes (they re-freeze criteria) and Herd's state files. `pr`: a check may need the PR."""
    d = _dir(root, slug)
    read = [n for n in notes if n["kind"] in ("human-change", "owned-changed") or n.get("attack")]
    state = [_file_sha(d, f) for f in ("start.json", "red.json", "frozen.json", "pr", "owned.json")]
    return hashlib.sha1(json.dumps([read, state, owned_files(root, slug)], sort_keys=True).encode()).hexdigest()


RED_STATE = ("red.json", "frozen.json", "red-tests.json")  # the red-first record herd done re-reads (#414, #420)
RED_TEST_MAX = 200_000  # bytes: a larger new test file is not copied at the red run


def _state_files(d):
    return {f: _file_sha(d, f) for f in RED_STATE}


def unchanged_evidence(root, slug):
    """The stored evidence when a new verify would read the same inputs as the one that wrote it, else None.
    Outside git there is no content id, so nothing is ever unchanged; anything unreadable runs the checks."""
    try:
        ev = load_evidence(root, slug)
        if (ev and ev.get("content") and ev["content"] == task_content(root, slug)
                and ev["task_sha"] == _task_sha(root, slug)
                and ev.get("verified_inputs") == _verify_inputs(root, slug, load_notes(root, slug))
                and ev.get("named_files", {}) == named_files(root, slug)):
            report(ev)  # a hand-edited or half-written file is not reused
            return ev
    except STATE_ERRORS:
        pass
    return None


def verify(root, slug, refreeze=True):  # noqa: C901
    task = valid_task(root, slug)
    standard = task.get("route", "standard") not in LIGHT_ROUTES  # quick and docs have no attacks; fix has them all
    # the first verify (no red.json yet) refuses, before any check runs or anything is written
    missing = (unlogged_attacks(root, slug) if standard and not (_dir(root, slug) / "red.json").exists()
               and rule_on("first-verify-attacks") else [])
    if missing:
        raise ValueError(f"first verify refused: {len(missing)} of {len(FIRST_VERIFY_ATTACKS)} standard attacks have "
                         "no note; no check was run and nothing was written\n  " + "\n  ".join(missing))
    lacking = (first_verify_programs(root, slug, task) if standard and not (_dir(root, slug) / "red.json").exists()
               and rule_on("program-missing") else [])
    where = (f"\n  The folder is .herd/tasks/{slug}/owned/cases: solve one case by hand in it, <name>.in (the input) and "
             "<name>.out (the whole expected stdout)" if lacking and "--cases" in lacking[0] else "")
    if lacking:  # on 0.24.14 five SWE-bench runs logged other-reading bare, then met a frozen note at `herd done`
        raise ValueError("first verify refused: `herd done` would refuse this other-reading note, and from this verify "
                         "on the note and the owned cases are frozen; no check was run and nothing was written\n  "
                         + "\n  ".join(lacking) + where)
    d = _dir(root, slug)
    owned_on = _owned_marked(root, slug, task)  # owned.json is written by the first verify, read before red.json
    owned_first = not (d / "red.json").exists() and not (d / "evidence.json").exists()
    prev = _state(_dir(root, slug) / "evidence.json", {}) or {}
    outputs = set(prev.get("check_outputs") or [])
    before = _work_files(root, git_state(root), outputs)  # what the checks see (issue #413); reuses this command's read
    results = []
    checks_began = time.monotonic()
    snapshot = {c["id"]: {"text": c["text"], "source": c["source"], "check": c["check"]} for c in task["criteria"]}
    for c in task["criteria"]:
        r = {"id": c["id"], "text": c["text"], "source": c["source"], "check": c["check"],
             "coverage": c.get("coverage"), "exit_code": None, "output_tail": "", "status": "unchecked",
             "zero_tests": False}
        if c["check"].strip():
            began = time.monotonic()
            r["exit_code"], out = run_check(root, c["check"], c.get("timeout_s", DEFAULT_TIMEOUT), full=True)
            r["seconds"] = _elapsed(began)
            r["output_tail"] = out[-TAIL_CHARS:]
            r["status"] = "passing" if r["exit_code"] == 0 else "failing"
            r["zero_tests"] = r["status"] == "passing" and ran_zero_tests(out)  # proves nothing: herd done refuses
        results.append(r)
    summary = {s: sum(r["status"] == s for r in results) for s in ("passing", "failing", "unchecked")}
    _broken_first_guard(root, slug, results)
    _fix_first_guard(root, slug, task, results)
    declared = []  # issue #428: herd.toml [environment] typecheck and build, run like checks, not red first
    for name, cmd in herd_preflight.declared(root).items():
        began = time.monotonic()
        code, out = run_check(root, cmd, DEFAULT_TIMEOUT)
        declared.append({"name": name, "check": cmd, "exit_code": code, "output_tail": out[-TAIL_CHARS:],
                         "status": "passing" if code == 0 else "failing", "seconds": _elapsed(began)})
    ran_notes = load_notes(root, slug)  # a note logged while the attacks run makes the next verify run again
    owned_fault, owned_lost = owned_step(root, slug, ran_notes, owned_on, owned_first, full=refreeze or owned_first)
    attacks = run_attacks(root, ran_notes, {r["id"]: r for r in results})
    fixed_checks = []  # issue #423: a fixed note with --check keeps its lesson as a test, run like an attack
    for n in ran_notes:
        if n.get("kind") == "fixed" and n.get("check"):
            code, out = run_check(root, n["check"], n.get("timeout_s", DEFAULT_TIMEOUT))
            fixed_checks.append({"text": n["text"], "check": n["check"], "exit_code": code,
                                 "status": "passing" if code == 0 else "failing", "output_tail": out[-TAIL_CHARS:]})
    checks_s = _elapsed(checks_began)
    notes = load_notes(root, slug)  # verify writes no note: one read for the rest of it
    snap = git_state(root, fresh=True)  # the one git read of this verify, after the checks changed files
    moved = _changed_by_checks(root, before, snap)
    made = sorted(outputs | {e[4] for e in (snap or {}).get("entries", []) if e[0] == "??" and before is not None
                             and e[4] not in before and not e[4].startswith(".herd/")})  # scratch the checks wrote
    head = (snap or {}).get("oid") or "none"
    dirty = uncommitted(snap)
    if (d / "started").exists() and not (d / "start.json").exists():  # a task from before Herd 0.4.0, or deleted:
        req = d / "request.md"  # red first cannot be checked (herd done wants a --late-red reason), the risk is
        toml_path = Path(root) / "herd.toml"  # triaged again from the goal and the request, and the criteria
        risk = herd_triage.build_record("task", 0, task["goal"] + "\n" + (req.read_text() if req.exists() else ""), {},
                                        toml_path.read_text() if toml_path.exists() else "")["risk"]["effective"]
        (d / "start.json").write_text(json.dumps({"head": None, "legacy": True, "risk": risk}) + "\n")
        if not (d / "frozen.json").exists():  # are frozen from now on
            (d / "frozen.json").write_text(json.dumps(snapshot))
    start = _state(d / "start.json", {})  # missing or corrupt: red first and the stored risk are unknown
    changed = changed_since(root, start.get("head"), snap)
    if owned_on:  # the reach check reads this verify's one list of changed files
        _mark_owned(attacks, owned_fault or owned_reach(root, slug, ran_notes, start, changed or []))
    red_path, frozen_path = d / "red.json", d / "frozen.json"
    checked = [r for r in results if r["status"] != "unchecked"]
    mine = task_changes(root, start, changed)
    size = fix_size(root, start, mine) if task.get("route") == "fix" else None
    not_docs = docs_faults(root, start, mine) if task.get("route") == "docs" else None
    lost = [f.name for f in (d / "start.json", red_path, frozen_path) if f.exists() and _state(f, None) is None]
    if owned_lost:
        lost.append("owned.json")  # the owned freeze is gone or unreadable: a human restores it, or cancels
    if not red_path.exists() and (_state(d / "evidence.json", {}) or {}).get("red"):
        lost.append("red.json")  # deleted after the red run (issue #414): never record a new red run from the build
    if (d / "evidence.json").exists() and not frozen_path.exists():
        lost.append("frozen.json")  # deleted after the first verify: never re-freeze the edited criteria
    elif not frozen_path.exists():  # the human criteria are frozen at the first verify, checked or not
        frozen_path.write_text(json.dumps(snapshot))
    first = not red_path.exists() and bool(checked) and "red.json" not in lost
    if first:  # first verify with a runnable check: how many were red, and what code already existed
        fz = _state(frozen_path, {})  # the checks the red run saw are the baseline for "check changed"
        frozen_path.write_text(json.dumps({cid: dict(fz.get(cid, s), check=s["check"]) for cid, s in snapshot.items()}
                                          | {cid: c for cid, c in fz.items() if cid not in snapshot}))
        red_path.write_text(json.dumps({
            "at": now(), "at_epoch": datetime.now(timezone.utc).timestamp(), "notes": len(notes),
            "failed": sum(r["status"] == "failing" for r in checked), "total": len(checked),
            "failing_ids": [r["id"] for r in checked if r["status"] == "failing"],
            "code_before": None if mine is None else [f for f in mine if is_code(f, root)], "seen": mine or [],
            "stashed": _stashed_since(root, start.get("stashes"), snap)}))
        (d / "red-tests.json").write_text(json.dumps(_new_tests(root, start.get("head"), mine or [])))
    red = _state(red_path, {}) or None
    red_unreadable = sorted(set(lost)) or False
    hidden = []  # code that existed before the first verify but was moved aside for it (mv keeps the mtime)
    if red and mine is not None and red.get("at_epoch"):
        for f in mine:
            try:
                old = (Path(root) / f).stat().st_mtime < red["at_epoch"] - 1
            except OSError:
                old = False
            if is_code(f, root) and f not in set(red.get("seen") or []) and old:
                hidden.append(f)
    frozen = _state(frozen_path, {})
    for n in notes if not lost else []:  # the human changed their own criterion:
        cid = n["text"].split(":", 1)[0].strip() if n["kind"] == "human-change" else None  # `--human-change "C1: ..."`
        if (cid in frozen and cid not in snapshot and frozen[cid].get("by_note") != n["at"]
                and re.search(r"\b(drop|dropped|remove|removed|delete|deleted)\b", n["text"], re.I)):
            del frozen[cid]  # the human dropped it: a note that says so, not one already used for a rewording
            frozen_path.write_text(json.dumps(frozen))
        elif (cid in snapshot and frozen.get(cid) != snapshot[cid] and frozen.get(cid, {}).get("by_note") != n["at"]
              and _quotes(snapshot[cid]["text"], n["text"])):  # the note quotes the new wording, as human_unquoted reads it
            frozen[cid] = dict(snapshot[cid], by_note=n["at"])
            frozen_path.write_text(json.dumps(frozen))
    req_path = d / "request.md"
    request_text = req_path.read_text() if req_path.exists() else None
    fixed = corrections(frozen, snapshot, request_text) if request_text is not None and not lost else None
    if fixed:  # the human criteria moved toward the request's words, keeping every earlier quote: re-freeze them
        for cid in fixed["corrected"]:
            frozen[cid] = dict(snapshot[cid], corrected=True)
        frozen_path.write_text(json.dumps(frozen))
    corrected = sorted(cid for cid, c in frozen.items() if c.get("corrected"))
    frozen = {cid: {k: v for k, v in c.items() if k not in ("by_note", "corrected")} for cid, c in frozen.items()}
    now_by_id = {c["id"]: c for c in task["criteria"]}
    human_changed = [(cid, "removed" if cid not in now_by_id else "changed") for cid, c in frozen.items()
                     if c["source"] == "human" and (cid not in now_by_id or _squash(now_by_id[cid]["text"]) != _squash(c["text"])
                                                    or now_by_id[cid]["source"] != "human")]
    checks_changed = [cid for cid, c in now_by_id.items() if frozen and cid in frozen and c["check"] != frozen[cid]["check"]]
    shared = {cid for ids in shared_human_checks([dict(c, id=cid) for cid, c in frozen.items()]) for cid in ids}
    human_checks = [cid for cid in checks_changed if frozen[cid]["source"] == "human"  # narrowing a shared check is
                    and not (cid in shared and narrowed_ok(frozen[cid]["check"], now_by_id[cid]["check"], task["criteria"]))]  # the fix
    added = [cid for cid in now_by_id if frozen and cid not in frozen]
    human_not_verbatim = human_unquoted(task, request_text, notes)
    uncovered = request_uncovered(task, request_text, notes)
    spec_uncovered = request_spec_uncovered(task, request_text, notes)
    spec_shared = request_spec_shared(task, request_text)
    warnings = (check_warnings(task, request_text, notes) + coverage_warnings(task) + length_warnings(task)
                + input_warnings(task) + reading_quote_warnings(task, request_text)
                + (late_attacks(root, slug, red) if standard else [])
                + ([_fix_limit_line(slug, size)] if _fix_over(size) else [])
                + ([_docs_line(slug, not_docs)] if not_docs else []))
    fails_path = d / "fails.json"  # consecutive failing verifies per criterion, for the escalation rule
    fails = _state(fails_path, {})
    fails = {r["id"]: fails.get(r["id"], 0) + 1 if r["status"] == "failing" and not first else 0 for r in results}
    fails_path.write_text(json.dumps(fails))  # the intended red run is not a failed attempt
    cases_now, hand_now = owned_cases(root, ran_notes)
    timing, started_path = None, d / "started"
    if started_path.exists():  # wall clock from `herd init`, so it includes any waiting on the human
        started = started_path.read_text().strip()
        timing = {"started_at": started, "elapsed_s": _secs(started, now())}
        if red:
            timing["first_verify_s"] = _secs(started, red["at"])
    ev = {"task": slug, "goal": task["goal"], "at": now(), "head": head, "dirty": dirty,
          "route": task.get("route", "standard"), "test_budget": task.get("test_budget"),
          "known_limits": task.get("known_limits"), "notes": notes,
          "inputs": task.get("inputs"), "red": {"failed": red.get("failed", 0), "total": red.get("total", 0), "code_before": red.get("code_before"),
                  "failing_ids": red.get("failing_ids"), "code_hidden": hidden, "stashed": red.get("stashed") or []} if red else None, "red_unreadable": red_unreadable, "timing": timing,
          "human_not_verbatim": human_not_verbatim, "request_uncovered": uncovered, "spec_uncovered": spec_uncovered, "spec_shared": spec_shared, "risk": risk_of(root, start, changed if changed is not None else changed_since(root, "HEAD", snap)),
          "legacy": bool(start.get("legacy") or not start), "human_changed": human_changed, "human_corrected": corrected, "checks_changed": checks_changed, "human_checks_changed": human_checks,
          "added_after_red": added,
          "warnings": warnings, "escalate": [cid for cid, n in fails.items() if n >= ESCALATE_AFTER],
          "fingerprint": fingerprint(root, snap), "content": task_content(root, slug, snap), "task_sha": _task_sha(root, slug),
          "verified_inputs": _verify_inputs(root, slug, ran_notes), "attack_notes": _attack_sig(ran_notes),
          "state_files": _state_files(d),
          "results": results, "summary": summary, "attacks": attacks, "seconds": checks_s,
          "owned": owned_on, "owned_files": owned_files(root, slug), "owned_cases": cases_now, "owned_hand": hand_now,
          "fix_size": size, "changed_by_checks": moved, "check_outputs": made,
          "named_files": named_files(root, slug), "not_docs": not_docs} | ({"declared": declared} if declared else {}) \
        | ({"fixed_checks": fixed_checks} if fixed_checks else {})
    flaky = _flaky(prev, ev)
    if flaky:
        ev["flaky"] = flaky
    (d / "evidence.json").write_text(json.dumps(ev, indent=2))
    return ev


def copy_of_work(root, dest):
    """Copy the work (no .git, no .herd) to `dest`; the environment to run its checks with, where the copy's own code
    comes first, not an editable install of the working tree."""
    shutil.copytree(root, dest, symlinks=True, ignore=lambda d, names: [
        n for n in names if (Path(d) == Path(root) and n in (".git", ".herd")) or n == "__pycache__"
        or not (os.path.islink(os.path.join(d, n)) or os.path.isfile(os.path.join(d, n))
                or os.path.isdir(os.path.join(d, n)))])
    return dict(herd_regression.start_env(dest), PYTHONDONTWRITEBYTECODE="1")


def counter_check(root, slug):
    """Issue #422, break it on purpose: copy the work (no .git, no .herd) to a temporary folder, put the task's
    changed code files (not tests) back as they were at `herd init`, and run every criterion check and attack command
    there. A check that still passes there does not show the change. Writes counter.json, tied to the evidence's
    content id; the working tree is never written. Returns the record.

    On a fix task whose first verify saw no check fail, C1 also runs in an untouched copy: `proven` says it passes
    there and fails without the change, which `_fix_problems` takes in place of the red run."""
    ev = load_evidence(root, slug)
    if ev is None or _stale(root, slug, ev):
        raise ValueError("run `herd verify` first: --counter checks the evidence of the current work")
    start = _state(_dir(root, slug) / "start.json", {}) or {}
    head = start.get("head")
    if not head:
        raise ValueError("--counter needs the commit at `herd init`: this task has none")
    mine = task_changes(root, start, changed_since(root, head)) or []
    code = sorted(f for f in mine if is_code(f, root) and not _test_path(f))
    if not code:
        raise ValueError("--counter found no changed code file to put back: nothing to break")
    checks = [(r["id"], r["check"]) for r in ev["results"] if r["check"].strip()]
    checks += [(f"attack {a['attack']}", a["check"]) for a in ev.get("attacks") or [] if a.get("check")]
    late = ev.get("route") == "fix" and (ev.get("red") or {}).get("failed") == 0
    with tempfile.TemporaryDirectory(prefix="herd-counter-") as tmp:
        kept = {}
        if late:
            env = copy_of_work(root, Path(tmp) / "kept")
            kept = {cid: run_check(Path(tmp) / "kept", cmd, DEFAULT_TIMEOUT, env=env)[0]
                    for cid, cmd in checks if cid == "C1"}
        work = Path(tmp) / "work"
        env = copy_of_work(root, work)
        for f in code:
            old = subprocess.run(["git", "show", f"{head}:./{f}"], cwd=root, capture_output=True)
            target = work / f
            if target.is_symlink() or target.exists():
                target.unlink()
            if not old.returncode:  # a file new since init is removed
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(old.stdout)
        ran, proven = [], []
        for cid, cmd in checks:
            exit_code, out = run_check(work, cmd, DEFAULT_TIMEOUT, full=True, env=env)
            ran.append({"id": cid, "check": cmd, "exit_code": exit_code})
            if (kept.get(cid) == 0 and exit_code and not broken_reason(work, exit_code, out)
                    and not ran_zero_tests(out)):  # a timeout, a check that could not run or an empty run is no red
                proven.append(cid)
    rec = {"at": now(), "content": ev.get("content"), "task_sha": ev["task_sha"], "reverted": code,
           "checks": ran, "passes_without": [x["id"] for x in ran if x["exit_code"] == 0]} \
        | ({"proven": proven} if late else {})
    (_dir(root, slug) / "counter.json").write_text(json.dumps(rec, indent=2) + "\n")
    return rec


def counter_record(root, slug, ev):
    """counter.json when it was made on the work this evidence describes, else None."""
    rec = _state(Path(_dir(root, slug)) / "counter.json", None)  # Path: tests mock _dir with a str
    return rec if (isinstance(rec, dict) and rec.get("content") and rec.get("content") == ev.get("content")
                   and rec.get("task_sha") == ev.get("task_sha")) else None


def counter_lines(root, slug, ev):
    """The criteria that pass without the change, from a counter.json of this evidence: refused at high risk, and C1
    on the fix route (rule passes-without-change)."""
    rec = counter_record(root, slug, ev)
    if rec is None:
        return []
    ids = [i for i in rec.get("passes_without") or [] if not str(i).startswith("attack ")]
    if (ev.get("risk") or {}).get("effective") != "high":
        ids = [i for i in ids if ev.get("route") == "fix" and i == "C1"]
    return [f"{i} passes with the task's code put back as it was at `herd init` (`herd verify --counter`): its check "
            "does not show the change; make it test the new behaviour" for i in ids]


FLAKY_SAME = ("content", "task_sha", "verified_inputs", "named_files", "owned_files")


def _flaky(prev, ev):
    """Issue #421: {criterion id: when} for checks whose status flipped between two verifies of the same work (same
    content id, task.toml, inputs and named files). A mark stays for the task: only a note gives its cause."""
    marks = dict(prev.get("flaky") or {}) if isinstance(prev.get("flaky"), dict) else {}
    if not (isinstance(prev, dict) and prev.get("content") and all(prev.get(k) == ev.get(k) for k in FLAKY_SAME)):
        return marks
    before = {r.get("id"): r for r in prev.get("results") or [] if isinstance(r, dict)}
    for r in ev["results"]:
        b = before.get(r["id"])
        if b and b.get("check") == r["check"] and {b.get("status"), r["status"]} == {"passing", "failing"}:
            marks.setdefault(r["id"], ev["at"])
    return marks


def flaky_open(ev, notes):
    """The flaky criteria with no `herd note --fixed "<id>: <cause>"` logged at or after the mark."""
    return [cid for cid, at in sorted((ev.get("flaky") or {}).items())
            if not any(n.get("kind") == "fixed" and str(n.get("text", "")).split(":", 1)[0].strip() == cid
                       and str(n.get("at", "")) >= str(at) for n in notes)]


def _check_programs(attack, check, programs):
    """--refuses and --example go with --check on their own attacks and need a command."""
    for kind, cmd in programs.items():
        if cmd is None:
            continue
        if attack not in PROGRAM_FLAGS[kind] or check is None or not cmd.strip():
            raise ValueError(f"--{kind} goes with --attack {' or '.join(PROGRAM_FLAGS[kind])} and --check (or --covered-by), "
                             "and needs a command")
        if _na_program(kind, attack, cmd) and not cmd.split(":", 1)[1].strip():
            raise ValueError(f'--{kind} "n/a:" needs a reason')


def _check_covered_by(root, slug, attack, check, cid):
    """The criterion id of --covered-by, or ValueError."""
    if attack not in COVERABLE or check is not None:
        raise ValueError(f"--covered-by goes with --attack {' or '.join(COVERABLE)}, in place of --check")
    crit = load_task(root, slug).get("criteria")
    ids = [c["id"] for c in crit if isinstance(c, dict) and isinstance(c.get("id"), str)] if isinstance(crit, list) else []
    if cid.strip() not in ids:
        raise ValueError(f"--covered-by {cid.strip() or '(empty)'}: no such criterion in task.toml; "
                         f"criteria: {', '.join(ids) or 'none'}")
    return cid.strip()


def _check_limits(root, slug, kind, limits):
    """The criterion id (or "none") of --limits, or ValueError."""
    if kind != "open":
        raise ValueError("--limits goes with --open")
    if limits.strip().lower() == "none":
        return "none"
    crit = load_task(root, slug).get("criteria")
    ids = [c["id"] for c in crit if isinstance(c, dict) and isinstance(c.get("id"), str)] if isinstance(crit, list) else []
    if limits.strip() not in ids:
        raise ValueError(f"--limits {limits.strip() or '(empty)'}: no such criterion in task.toml; give one of "
                         f"{', '.join(ids) or 'none'}, or none")
    return limits.strip()


def limited_human(root, slug, ev, notes):
    """Still-open notes that say they leave a human criterion partly unmet: (open note number, criterion id)."""
    human = {r["id"] for r in ev["results"] if r.get("source") == "human"}
    return [(i, n["limits"]) for i, n, closer in open_notes(notes) if closer is None and n.get("limits") in human]


def _check_expect(root, slug, example, expect, changed):
    """The note fields for --expect and --expect-changed, or ValueError. From the first verify on, the expected
    text is frozen: a different one (or the first one) needs a reason, which the report lists."""
    if expect is None and changed is None:
        return {}
    if expect is None or example is None or not expect.strip():
        raise ValueError(f"--expect goes with --example and needs a text (--expect-changed goes with --expect); {EXPECT_HINT}")
    try:
        expect.encode()
    except UnicodeEncodeError:  # raw bytes from the shell: no output could match, and no report could show them
        raise ValueError("--expect is not valid UTF-8 text") from None
    was = next((n["expect"] for n in reversed(load_notes(root, slug)) if n.get("expect")), None)
    d = _dir(root, slug)  # any state of a verify: deleting one file does not unfreeze
    frozen = any((d / f).exists() for f in ("frozen.json", "red.json", "evidence.json"))
    if not (frozen and expect.strip() != was):
        if changed is not None:
            raise ValueError("--expect-changed goes only with an --expect that differs from the frozen one, "
                             "after the first herd verify")
        return {"expect": expect.strip()}
    if not (changed or "").strip():
        raise ValueError(("the expected text is frozen since the first herd verify" if was else
                          "no expected text was logged before the first herd verify") +
                         ': give --expect-changed "<reason>"; the final report lists it')
    return {"expect": expect.strip(), "expect_was": was, "expect_changed": changed.strip()}


class CloseRefused(ValueError):
    """A `--closes` that names no open note: shown as one line, without the usage."""


def open_notes(notes):
    """The open notes in the order logged, as (number, note, the note that closed it or None). The number, from 1,
    counts open notes only; the log is append-only, so it never changes."""
    closed = {n["closes"]: n for n in notes if n["kind"] == "fixed" and n.get("closes")}
    opened = [n for n in notes if n["kind"] == "open"]
    return [(i, n, closed.get(i)) for i, n in enumerate(opened, 1)]


def _still_open(notes):
    return [n["text"] for _, n, closer in open_notes(notes) if closer is None]


def _note_when(n):
    return fmt_duration(n["elapsed_s"]) if n.get("elapsed_s") is not None else n.get("at", "?")


def _note_labels(notes):
    """The kind of each note as the report shows it: open notes carry their number and, once closed, when."""
    labels = {id(n): f"open #{i}" + (f" (closed at {_note_when(c)})" if c else "") for i, n, c in open_notes(notes)}
    return [labels.get(id(n), n["kind"]) for n in notes]


def _check_closes(root, slug, kind, closes):
    """The number of the open note that `--closes` names."""
    if kind != "fixed":
        raise CloseRefused("--closes goes with --fixed")
    m = re.fullmatch(r"#?([0-9]{1,9})", closes.strip())
    if not m:
        raise CloseRefused(f"--closes takes the number of an open note, such as 1, not `{closes[:40]}`")
    number = int(m.group(1))
    found = {i: closer for i, _, closer in open_notes(load_notes(root, slug))}
    if number not in found:
        raise CloseRefused(f"--closes {number}: there is no open note #{number} ({len(found)} logged)")
    if found[number]:
        raise CloseRefused(f"--closes {number}: open note #{number} is already closed")
    return number


def add_note(root, slug, kind, text, attack=None, check=None, timeout=None, extra=None, refuses=None,  # noqa: C901
             example=None, covered_by=None, expect=None, expect_changed=None, closes=None, cases=None, limits=None):
    """Append a note to the task's log: one of NOTE_KINDS (found, fixed, open for a known limit, tried for an
    adversarial attempt, decision, late-red, human-change).

    attack names which standard attack a tried note covers (one of ATTACKS); check is the command that
    shows it, run by `herd verify`. An attack that cannot apply has no check and text starting `n/a:`.
    refuses and example are commands that run the program itself (PROGRAM_FLAGS). expect is the text the
    example's stdout must contain; expect_changed is why it differs after the first verify. covered_by is a criterion id
    whose check stands for the attack's command, for the attacks in COVERABLE. closes is the number of the open
    note that a fixed note resolves. limits is the criterion id an open note leaves partly unmet, or "none".
    Returns the number of the open note written or closed, else None."""
    if kind not in NOTE_KINDS:
        raise ValueError(f"note kind must be one of {NOTE_KINDS}")
    if limits is not None:
        limits = _check_limits(root, slug, kind, limits)
    if attack is not None and (kind != "tried" or attack not in ATTACKS):
        raise ValueError(f"--attack goes with --tried and is one of: {', '.join(ATTACKS)}")
    if check is not None and ((attack is None and kind != "fixed") or not check.strip()):
        raise ValueError("--check goes with --attack (or --fixed, issue #423) and needs a command")
    if timeout is not None and (check is None or timeout <= 0):
        raise ValueError("--timeout goes with --check and is a positive number of seconds")
    if check is not None and re.match(r"\s*n/?a\b", check, re.I):  # issue #335: a reason is not a command
        raise ValueError(f'--check takes a command, not "{check.strip()[:40]}": for an attack that cannot apply, '
                         f'drop --check and start the note text with the reason: herd note --tried --attack '
                         f'{attack or "<name>"} "n/a: <reason>"')
    if covered_by is not None:
        covered_by = _check_covered_by(root, slug, attack, check, covered_by)
    programs = {"refuses": refuses, "example": example}
    _check_programs(attack, check or covered_by, programs)
    if not text.strip():
        raise ValueError("note text is empty")
    if attack == "other-reading" and text.strip().lower() == "n/a:":
        raise ValueError('--attack other-reading "n/a:" needs a reason')
    if kind == "owned-changed" and not (_dir(root, slug) / "owned.json").exists():
        raise ValueError("--owned-changed goes after the first herd verify: the owned folder is not frozen until then")
    if cases is not None:
        if example is None:
            raise ValueError("--cases goes with --example: the command runs once per case, {in} is the case's input path")
        if expect is not None or expect_changed is not None:
            raise ValueError("--cases and --expect cannot be logged together: each case's .out holds the expected output")
        if "{in}" not in example:
            raise ValueError("--example with --cases needs {in}: the case's input path, from the project root")
        cases = _cases_rel(root, slug, cases)
    expected = _check_expect(root, slug, example, expect, expect_changed)
    closes = None if closes is None else _check_closes(root, slug, kind, closes)
    if attack and check is None and covered_by is None and not text.strip().lower().startswith("n/a:"):
        raise ValueError(f'--attack {attack} needs --check "<command that shows the attack>", run by herd verify; '
                         'an attack that cannot apply needs text starting "n/a:" with the reason')
    d, started = _dir(root, slug), _dir(root, slug) / "started"
    t = now()
    rec = {"at": t, "kind": kind, "text": text.strip(),
           "elapsed_s": _secs(started.read_text().strip(), t) if started.exists() else None}
    given = {"attack": attack or None, "check": check, "covered_by": covered_by, **programs, "cases": cases}
    rec.update({k: v.strip() for k, v in given.items() if v is not None})
    rec.update(expected)
    if timeout is not None:
        rec["timeout_s"] = timeout
    rec.update(extra or {})
    rec.update({} if closes is None else {"closes": closes})
    rec.update({} if limits is None else {"limits": limits})
    with open(d / "notes.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    return len(open_notes(load_notes(root, slug))) if kind == "open" else closes


def full_rules(ev):
    """The standard route at medium and high risk: required fields and the attacks' program runs apply."""
    return ev.get("route") not in LIGHT_ROUTES and (ev.get("risk") or {}).get("effective") in ("medium", "high")


def _refusals_not_run(ev):
    """Attacks whose latest note states `n/a:` instead of a --refuses command: never shown as proven."""
    latest = {a["attack"]: a for a in ev.get("attacks") or []}
    return [f"{name} refusal not run: {a['refuses']}" for name, a in latest.items()
            if _na_program("refuses", name, a.get("refuses") or "")]


def final_report(root, slug, ev, notes):
    """The run skill's six-line final report, filled from the evidence and the notes."""
    results = ev["results"]
    proven = [r for r in results if r["status"] == "passing" and not r.get("zero_tests")]
    branch = _branch(root) or "no branch"
    done = (f"{ev['goal']}; committed on {branch} at {ev['head'][:7]}" if not ev.get("dirty")
            else f"{ev['goal']}; not committed, on {branch}")
    pr = _dir(root, slug) / "pr"
    where = str((_dir(root, slug) / "evidence.md").relative_to(root)) + (f" and {pr.read_text().strip()}" if pr.exists() else "")
    gaps = [f"{r['id']} {r['status']}" for r in results if r["status"] != "passing"]
    gaps += [f"{r['id']} ran zero tests" for r in results if r.get("zero_tests")]
    gaps += _still_open(notes) + _refusals_not_run(ev) + _rule_lines(ev, notes)
    caveats = [f"{n['kind']}" + (f" at {fmt_duration(n['elapsed_s'])}" if n.get("elapsed_s") is not None else "")
               + f": {n['text']}" for n in notes if n["kind"] in ("found", "fixed")]
    caveats += [f"open #{i} opened at {_note_when(n)}, closed at {_note_when(c)}: {n['text']}"
                for i, n, c in open_notes(notes) if c]
    stop = load_stop(root, slug)
    guarded = guard_line(notes)
    caveats = ([stop_line(stop)] if stop else []) + ([guarded] if guarded else []) + caveats
    if ev.get("regression_summary", "").startswith("not checked"):
        caveats.append("regression suite " + ev["regression_summary"])
    decisions = [n["text"] for n in notes if n["kind"] == "decision"]
    if review := herd_review.summary(sys.modules[__name__], root, slug):
        decisions.append(review)
    run = _example_run(ev)
    example = [f"Example: {_tick_span(run[0])}; expected {run[1]}; output tail: "
               f"{' / '.join(run[2].splitlines())[-200:] or '(none)'}"] if run else []
    regression = ("; regression check: " + ev["regression_summary"]
                  if ev.get("regression_summary") and not ev["regression_summary"].startswith("not checked") else "")
    return [f"Done: {done}.",
            f"Proven: {len(proven)} of {len(results)} criteria{regression}; evidence in {where}.",
            f"Not proven: {'; '.join(gaps) if gaps else 'nothing open'}.",
            f"Caveats: {'; '.join(caveats) if caveats else 'none'}.",
            f"Decisions: {' | '.join(decisions) if decisions else 'none recorded'}.",
            f"Limits: {(ev.get('known_limits') or 'none stated').rstrip('.')}. {not_checked_line(ev)}.", *example]


def load_notes(root, slug):
    """The task's notes, in order. A line that is not a JSON object (a write cut short) is refused by its number."""
    p = _dir(root, slug) / "notes.jsonl"
    notes = []
    for n, line in enumerate(p.read_text(errors="replace").splitlines() if p.exists() else [], 1):
        try:
            note = json.loads(line) if line.strip() else None
        except ValueError:
            note = False
        if note is False or note is not None and not (isinstance(note, dict) and isinstance(note.get("kind"), str)):
            raise ValueError(f"{p} line {n} is not a note (a JSON object with a kind): fix or remove that line")
        if note is not None:
            notes.append(note)
    return notes


def load_evidence(root, slug):
    """The last verify's evidence, or None when there is none. ValueError when it is unreadable or of the wrong
    shape, with the next step: `herd verify` writes it again."""
    p = _dir(root, slug) / "evidence.json"
    if not p.exists():
        return None
    ev = _state(p, None)
    if not (ev and isinstance(ev.get("results"), list) and "task_sha" in ev and "fingerprint" in ev):
        raise ValueError(f"{p} is unreadable or not Herd's evidence: run `herd verify` to write it again")
    return ev


BATCH_S = 5
MAX_PR_NOTES = 60  # keeps the PR description well under GitHub's 65,536-character limit
PR_URL = re.compile(r"https?://\S+")  # what `herd pr` records
PR_REFRESH_S = 60  # `herd verify` must not hang on `gh`
PR_PUSH_S = 300  # `herd pr`'s git push


def _largest_batch(notes):
    """Most notes whose timestamps fall inside one BATCH_S window (a sign they were logged together). Attack notes
    do not count: they are written together, before building."""
    times = sorted(_secs("2000-01-01T00:00:00Z", n["at"]) for n in notes
                   if n.get("at") and n.get("kind") != "guard" and not n.get("attack"))
    best = 0
    for i, t in enumerate(times):
        best = max(best, sum(1 for u in times[i:] if u - t <= BATCH_S))
    return best


def _attack_state(a):
    return "vacuous" if a.get("vacuous") else "zero" if a.get("zero_tests") else a["status"]


def _attack_what(a, md=False):
    """The attack's parts as labelled fields, each command on its own so it can be copied, with why one failed:
    `check CMD; refuses CMD: exit 0, needs 1 to 125`. md: for evidence.md, each command in its own backticks.
    covered-by names a criterion and n/a a reason, not commands; an attack without either shows its text."""
    if not (a.get("check") or a.get("covered_by")):
        return a["text"]
    parts = []
    for key in ("check", "covered_by", "refuses", "example", "expect"):
        v = a.get(key) if key != "expect" or a.get("example") else None
        if v:
            plain = key == "covered_by" or v.lower().startswith("n/a:") or not md
            why = a.get(f"{key}_fault")
            parts.append(f"{key.replace('_', ' ')} {v if plain else f'`{v}`'}" + (f": {why}" if why else ""))
    return (", " if md else "; ").join(parts)


def _attack_states(attacks):
    """State per standard attack from its latest note: (state, command or n/a text). A later note replaces an
    earlier one, so a mistyped or renamed command never blocks for good; earlier commands that now fail
    stay visible through _superseded_failing."""
    return {a["attack"]: (_attack_state(a), _attack_what(a)) for a in attacks or []}


def _superseded_failing(attacks):
    """Earlier commands, replaced by a later note for the same attack, that fail at this verify."""
    latest = {a["attack"]: i for i, a in enumerate(attacks or [])}
    return [a for i, a in enumerate(attacks or []) if a["status"] == "failing" and latest[a["attack"]] != i]


def _attack_line(notes, attacks):
    """`Adversarial pass: ...` with each standard attack's verified state; None when nothing was tried."""
    tried = [n for n in notes if n["kind"] == "tried"]
    if not tried:
        return None
    best = _attack_states(attacks)
    attacks_by = {a["attack"]: a for a in attacks or []}  # the latest note per attack, as _attack_states
    words = {"passing": "passing", "failing": "failing", "zero": "ran zero tests", "vacuous": "runs no project code"}
    parts = [f"{a} {best[a][1]}" if best[a][0] == "na" else f"{a} has no command" if best[a][0] == "nocheck"
             else f"{a} {words[best[a][0]]} ({_attack_what(attacks_by[a], md=True)})" for a in ATTACKS if a in best]
    missing = [a for a in ATTACKS if a not in best]
    na = sum(best[a][0] == "na" for a in ATTACKS if a in best)  # shown first: n/a attacks tested nothing (0.21.7)
    return (f"Adversarial pass: {len(tried)} attempt{'s' if len(tried) != 1 else ''} recorded"
            + (f", {na} of {len(ATTACKS)} attacks n/a" if na else "")
            + (f"; {'; '.join(parts)}" if parts else "") + (f"; missing: {', '.join(missing)}" if missing else ""))


def _first_line(text, limit=200):
    """For a review note of a 0.12.x task: its first line that is not the verdict; the notes keep the rest."""
    line = next((x.strip() for x in str(text).splitlines()
                 if x.strip() and not x.strip().startswith("HERD-REVIEW:")), "(no report)")
    return _clip(line, limit)


def _early_code(ev):
    """Code files that existed before the first verify: changed before it, or moved aside for it (a stash is
    reported separately, from red.json's `stashed`)."""
    red = ev.get("red") or {}
    return sorted(set(red.get("code_before") or []) | set(red.get("code_hidden") or []))


def _quoted(text):
    """An expected text on one line, newlines shown; "none" when there was none."""
    return "none" if text is None else json.dumps(text, ensure_ascii=False)


def _tick_span(command):
    """A command as a one-line code span outside a table, so its pipes stay as typed."""
    line, t = " ".join(command.splitlines()), _ticks(command)
    return f"{t}{line}{t}"


def _example_run(ev):
    """The latest other-reading example, as (command, expected text, output tail), or None."""
    a = {x["attack"]: x for x in ev.get("attacks") or []}.get("other-reading") or {}
    return (a["example"], _quoted(a.get("expect")), (a.get("example_output") or "").strip()) if a.get("example") else None


def _rule_lines(ev, notes):
    """What the run-rule checks found, one line each: red first, criteria changes, warnings."""
    out = []
    code = _early_code(ev)
    if ev.get("red") and ev["red"].get("code_before") is None:
        out.append("Red first not checked: the task started before Herd 0.4.0 or with no git commit"
                   + ("; human criteria frozen only from the upgrade" if ev.get("legacy") else ""))
    if ev.get("red_unreadable"):
        out.append("Red first and the criteria freeze are unknown: Herd's state files are missing or unreadable")
    if code:
        why = [n["text"] for n in notes if n["kind"] == "late-red"]
        out.append(f"Red first not proven: {', '.join(code[:5])}{' and more' if len(code) > 5 else ''} changed "
                   "before the first verify" + (f". Reason: {why[-1]}" if why else ""))
    if ev.get("human_corrected"):  # accepted without a note, shown for the human to confirm
        ids = ev["human_corrected"]
        out.append(f"{', '.join(ids)} corrected after the first verify to verbatim quotes of the request, keeping every "
                   f"earlier human quote: confirm the split; {'their checks' if len(ids) > 1 else 'its check'} may "
                   "not have been seen failing")
    out += [f"{cid} was removed after the first verify" if how == "removed" else f"{cid} changed after the first verify"
            for cid, how in ev.get("human_changed") or []]
    out += [f"{cid}: check changed after the first verify, so it was never seen failing"
            for cid in ev.get("checks_changed") or []]
    out += [f"{cid}: added after the first verify, so it was never seen failing" for cid in ev.get("added_after_red") or []]
    out += narrowed_claims(ev)
    if (ev.get("red") or {}).get("stashed"):
        out.append("Red first not proven: a git stash was made on this branch before the first verify")
    out += [f"Expected text changed after the first verify: {_quoted(n.get('expect_was'))} to "
            f"{_quoted(n.get('expect'))}. Reason: {n['expect_changed']}" for n in notes if n.get("expect_changed")]
    out += [f"Human criterion changed with the human's words, for you to confirm: {n['text']}"
            for n in notes if n["kind"] == "human-change"]
    return out


def _owned_changed_lines(notes):
    """Why the designer's cases moved after red: the first thing a human reads in the report and the PR."""
    changed = [n for n in notes if n["kind"] == "owned-changed"]
    return ["Changed after red (owned cases):",
            *[f"- {n['text']} (noted at {_note_when(n)})" for n in changed], ""] if changed else []


def report(ev, notes=None):  # noqa: C901
    s = ev["summary"]
    notes = ev.get("notes") or [] if notes is None else notes
    lines = [f"# Evidence: {ev['task']}", "", f"Goal: {ev['goal']}",
             f"Run at {ev['at']} on commit {ev['head'][:12]}" + (" plus uncommitted changes" if ev.get("dirty") else ""),
             f"Result: {s['passing']} passing, {s['failing']} failing, {s['unchecked']} unchecked"]
    lines[2:2] = _owned_changed_lines(notes)  # first, above the criteria
    if ev.get("route") in LIGHT_ROUTES:
        lines.append(f"Route: {ev['route']}")
    if ev.get("design"):
        lines.append(ev["design"])
    if ev.get("red"):
        lines.append(f"First verify: {ev['red']['failed']} of {ev['red']['total']} checks failed before the work")
    if ev.get("timing"):
        t = ev["timing"]
        first = f"; first verify at {fmt_duration(t['first_verify_s'])}" if "first_verify_s" in t else ""
        lines.append(f"Elapsed: {fmt_duration(t['elapsed_s'])} from herd init to this verify{first} "
                     "(wall clock, includes any waiting on the human)")
    if ev.get("human_not_verbatim"):
        lines.append("Human criteria not quoted verbatim from the request: " + ", ".join(ev["human_not_verbatim"])
                     + " (a human should confirm they were not narrowed)")
    if ev.get("request_uncovered"):
        lines.append("Success criteria the request lists with no human criterion: "
                     + "; ".join(_clip(i, 80) for i in ev["request_uncovered"]))
    if ev.get("test_budget"):
        lines.append(f"Test budget: {ev['test_budget']}")
    if ev.get("known_limits"):
        lines.append(f"Known limits: {ev['known_limits']}")
    if ev.get("counter_passes"):
        lines.append("Pass without the change (`herd verify --counter`): " + ", ".join(ev["counter_passes"]))
    if ev.get("flaky"):
        lines.append("Flaky checks (passed and failed on the same work): " + ", ".join(sorted(ev["flaky"])))
    fixed = [n for n in ev.get("notes") or [] if n.get("kind") == "fixed"]
    if any(n.get("check") for n in fixed):
        lines.append("Fixed with a test: " + "; ".join(f"{_clip(x['text'], 80)} ({x['status']})"
                                                       for x in ev.get("fixed_checks") or []))
    if any(not n.get("check") for n in fixed):
        lines.append("Fixed without a test (add one with `herd note --fixed \"...\" --check \"<cmd>\"`): "
                     + "; ".join(_clip(n["text"], 80) for n in fixed if not n.get("check")))
    if ev.get("declared"):
        lines.append("Declared checks: " + ", ".join(f"{x['name']} `{x['check']}` {x['status']}"
                                                     for x in ev["declared"]))
    lines.append(not_checked_line(ev))
    if ev.get("inputs"):
        lines.append(inputs_line(ev["inputs"]))
    if ev.get("route") not in LIGHT_ROUTES:
        lines.append(_attack_line(notes, ev.get("attacks")) or "Adversarial pass: not recorded")
    if ev.get("risk"):
        rk = ev["risk"]
        lines.append(f"Risk: {rk['effective']}" + (f" (changed files match {', '.join(rk['rules'])})" if rk["rules"] else ""))
    lines += _rule_lines(ev, notes)
    if ev.get("warnings"):
        lines += ["", "Warnings from herd check:"] + [f"- {w}" for w in ev["warnings"]]
    lines += ["", "| id | status | source | check |", "| --- | --- | --- | --- |"]
    for r in ev["results"]:
        took = "" if _seconds(r) is None else f" ({r['seconds']:.1f} s)"
        lines.append(f"| {r['id']} | {r['status']}{took} | {r['source']} | `{r['check'] or '-'}` |")
    zero = [r["id"] for r in ev["results"] if r.get("zero_tests")]
    if zero:
        lines += [""] + [f"Warning: {cid} passed but ran zero tests (its output says no tests ran), so it proves "
                         "nothing yet: point its check at real tests" for cid in zero]
    covered = [r for r in ev["results"] if r["source"] == "human" and str(r.get("coverage") or "").strip()]
    if covered:
        lines += ["", "Coverage of human criteria (what each check proves and does not):"]
        lines += [f"- {r['id']}: {r['coverage'].strip()}" for r in covered]
    if notes:
        count = {k: sum(n["kind"] == k for n in notes) for k in NOTE_KINDS}
        lines.append("")
        if count["found"] or count["fixed"] or count["open"]:
            left = len(_still_open(notes))
            lines.append(f"Caveats during the run: {count['found']} found, {count['fixed']} fixed, {left} open"
                         + (f", {count['open'] - left} closed" if count["open"] > left else ""))
        for n, label in zip(notes, _note_labels(notes)):
            when = f"{fmt_duration(n['elapsed_s'])} " if n.get("elapsed_s") is not None else ""
            text = " / ".join(x.strip() for x in n["text"].splitlines() if x.strip()) if n["kind"] == "review" else n["text"]
            lines.append(f"- {when}{label}: {text}")
        batch = _largest_batch(notes)
        if batch >= 3:
            lines.append(f"Note: {batch} notes were logged within {BATCH_S} s of each other, so their times show "
                         "when they were written, not when found.")
    for r in ev["results"]:
        if r["status"] == "failing":
            lines += ["", f"Failing {r['id']} (exit {r['exit_code']}), output tail:", "```", r["output_tail"].strip(), "```"]
    run = _example_run(ev)
    if run:
        fence = _ticks(run[2], least=3)
        lines += ["", f"Example: {_tick_span(run[0])}; expected {run[1]}; output tail:", fence, run[2], fence]
    lines += owned_lines(ev)
    if s["unchecked"]:
        lines += ["", "Unchecked criteria have no runnable check and are never counted as met."]
    return "\n".join(lines) + "\n"


def owned_lines(ev):
    """The designer's cases: each name with the sha1 (12 hex digits) of its .in and .out, then the hand case, 20
    lines of input and of expected output. Herd never runs the designer's answers: these are for the human to read."""
    out = []
    if ev.get("owned_cases"):
        out += ["", f"Owned cases, designer's, frozen at the first verify ({len(ev['owned_cases'])}):"]
        out += [f"- {c['name']}: in {c['in'] or 'missing'}, out {c['out'] or 'missing'}" for c in ev["owned_cases"]]
    h = ev.get("owned_hand")
    if h:
        for label, text in (("input", h["in"]), ("expected output", h["out"])):
            fence = _ticks(text, least=3)
            out += ["", f"Hand case {h['name']}, {label} (first {CASE_TAIL_LINES} lines):", fence, text, fence]
    return out


# ---- pull request ---------------------------------------------------------

def _cell(text):
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def _ticks(text, least=1):
    """A backtick run longer than any inside text, so a code span or fence cannot be broken by it."""
    return "`" * max(least, max((len(m) for m in re.findall(r"`+", text)), default=0) + 1)


def _code(text):
    t = _ticks(text)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{t}{pad}{_cell(text)}{pad}{t}"


def _clip(text, limit=60):
    """Long check commands are cut in the table; Reproduce has them in full."""
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def _stale(root, slug, ev):
    """The task or the work changed since the last verify. A commit alone changes neither: the content id decides;
    the HEAD fingerprint is the fallback outside git and for evidence without a content id."""
    if ev["task_sha"] != _task_sha(root, slug):
        return True
    if (ev.get("owned_files") or {}) != owned_files(root, slug):  # the content id skips .herd/: owned/ is compared here
        return True
    if "attack_notes" in ev and ev["attack_notes"] != _attack_sig(load_notes(root, slug)):  # an attack logged later
        return True
    if "named_files" in ev and ev["named_files"] != named_files(root, slug):  # an ignored deliverable changed (#412)
        return True
    if ev.get("content"):
        now_id = task_content(root, slug)
        if now_id is not None:
            return ev["content"] != now_id
    return ev["fingerprint"] != fingerprint(root)


def refresh_head(root, slug, ev):
    """Evidence that is still fresh after a commit names the final commit: keep the verified one as verified_head."""
    snap = git_state(root)
    head, dirty = (snap or {}).get("oid") or "none", uncommitted(snap)
    if head != ev["head"] or dirty != bool(ev.get("dirty")):
        ev = dict(ev, verified_head=ev.get("verified_head", ev["head"]), head=head, dirty=dirty)
        (_dir(root, slug) / "evidence.json").write_text(json.dumps(ev, indent=2))
    return ev


PR_FOOTER_START = "Opened by Herd with `herd pr`."  # how any version's footer line starts


def pr_body(root, slug):  # noqa: C901
    """The PR description, evidence first: what is proven and by which check, then what is not, then how to re-run."""
    task, ev, notes = load_task(root, slug), load_evidence(root, slug), load_notes(root, slug)
    head = [f"# Evidence: {slug}", "", f"**Goal:** {task['goal']}", ""]
    foot = ["", "---", f"{PR_FOOTER_START} Herd never merges: review the evidence above, then merge."]
    if ev is None:
        return "\n".join(head + ["No evidence yet: `herd verify` has not run. The next `herd pr` replaces this."]
                         + foot) + "\n"
    s, results = ev["summary"], ev["results"]
    head += _owned_changed_lines(notes)
    if design := design_line(root, slug):
        head += [design, ""]
    stale = _stale(root, slug, ev)
    if stale:
        fresh = ("**The evidence is stale:** the code or the task changed after the last `herd verify`, "
                 "so these results may no longer hold.")
    else:
        fresh = (f"The evidence is fresh: the checks ran at {ev['at']} on commit `{ev['head'][:12]}`"
                 + (" plus uncommitted changes." if ev.get("dirty") else "."))
    proven = [r for r in results if r["status"] == "passing" and not r.get("zero_tests")]
    zero = sum(bool(r.get("zero_tests")) for r in results)
    lines = head + [f"**Result:** {len(proven)} of {len(results)} criteria proven by a passing check "
                    f"({s['failing']} failing, {s['unchecked']} unchecked"
                    + (f", {zero} passed without running any test" if zero else "") + ").", "", fresh, ""]
    stop = load_stop(root, slug)
    if stop:
        lines += [stop_line(stop) + ".", ""]
    lines += [f"## What was proven at commit `{ev['head'][:12]}`, before later changes (stale: re-run `herd verify`)"
              if stale else "## What is proven", ""]
    passing = proven
    if passing:
        lines += ["| id | source | criterion | proof: the check that passed |", "| --- | --- | --- | --- |"]
        lines += [f"| {r['id']} | {r['source']} | {_cell(r['text'])} | {_code(_clip(r['check']))} exit 0 |"
                  for r in passing]
    else:
        lines.append("Nothing yet: no criterion has a passing check.")
    gaps = [f"- {r['id']} is failing (exit {r['exit_code']}): {r['text']}" for r in results if r["status"] == "failing"]
    gaps += [f"- {r['id']} is unchecked, never counted as met: {r['text']}" for r in results if r["status"] == "unchecked"]
    gaps += [f"- {r['id']} passed but ran zero tests, so it proves nothing yet" for r in results if r.get("zero_tests")]
    gaps += [f"- {cid} is a human criterion not quoted verbatim from the request" for cid in ev.get("human_not_verbatim") or []]
    gaps += [f"- The request's success criterion has no human criterion: {item}" for item in ev.get("request_uncovered") or []]
    gaps += [f"- The request states a behaviour no criterion quotes: {x}" for x in ev.get("spec_uncovered") or []]
    gaps += [f"- {r['id']}, what its check proves and does not: {r['coverage'].strip()}"
             for r in results if r["source"] == "human" and str(r.get("coverage") or "").strip()]
    if ev.get("known_limits"):
        gaps.append(f"- Known limits: {ev['known_limits']}")
    gaps += [f"- Open caveat: {text}" for text in _still_open(notes)]
    if ev.get("route") not in LIGHT_ROUTES and not any(n["kind"] == "tried" for n in notes):
        gaps.append("- No adversarial pass was recorded")
    elif ev.get("route") not in LIGHT_ROUTES:
        best = _attack_states(ev.get("attacks"))
        gaps += [f"- Attack {a} marked {best[a][1]}" for a in ATTACKS if best.get(a, ("",))[0] == "na"]
        gaps += [f"- {line}" for line in _refusals_not_run(ev)]
        gaps += [f"- Earlier {s['attack']} command now fails: {_attack_what(s, md=True)}" for s in _superseded_failing(ev.get("attacks"))]
        bad = [a + ("" if a not in best else {"failing": " (command fails)", "zero": " (command ran zero tests)",
                                              "nocheck": " (no command)", "vacuous": " (command runs no project code)"}
                    .get(best[a][0], "")) for a in ATTACKS if best.get(a, ("none",))[0] not in ("passing", "na")]
        if bad:
            gaps.append("- Standard attacks without a passing command: " + ", ".join(bad))
    gaps += [f"- {line}" for line in _rule_lines(ev, notes)]
    guarded = guard_line(notes)
    if guarded:
        gaps.append(f"- {guarded}: the agent tried these; check that nothing was done another way")
    if ev.get("warnings"):
        w = ev["warnings"]
        gaps.append(f"- {len(w)} `herd check` warning{'s' if len(w) != 1 else ''}"
                    + (f", first: {w[0]}" if len(w) > 1 else f": {w[0]}"))
    lines += ["", "## What is not proven", ""] + (gaps or ["- Nothing recorded, which is unusual: ask what the checks miss"])
    what = not_checked_line(ev).removeprefix("Not checked by Herd: ")
    lines += ["", "## Not checked by Herd", "", what[0].upper() + what[1:] + "."]
    lines += owned_lines(ev)
    details = [f"Route: {ev.get('route', 'standard')}"]
    if ev.get("red"):
        details.append(f"First verify: {ev['red']['failed']} of {ev['red']['total']} checks failed before the work")
    if ev.get("timing"):
        details.append(f"Elapsed: {fmt_duration(ev['timing']['elapsed_s'])} from `herd init` to the last verify")
    if ev.get("test_budget"):
        details.append(f"Test budget: {ev['test_budget']}")
    if ev.get("inputs"):
        details.append(inputs_line(ev["inputs"]))
    if _attack_line(notes, ev.get("attacks")):
        details.append(_attack_line(notes, ev.get("attacks")))
    # the reviewer's view ends here; the rest is collapsed, nothing is dropped
    count = {k: sum(n["kind"] == k for n in notes) for k in NOTE_KINDS}
    lines += ["", "<details><summary>Run details and caveat log "
              f"({count['tried']} tried, {count['found']} found, {count['fixed']} fixed)</summary>", ""]
    lines += [f"- {d}" for d in details]
    # ponytail: output tails stay out of the PR (they can hold secrets); the reviewer re-runs the check instead
    if notes:
        shown = [(n, label) for n, label in zip(notes, _note_labels(notes))
                 if n["kind"] != "guard"][:MAX_PR_NOTES]  # the Guard line above sums them
        lines += ["", "Caveats logged during the run:", ""]
        lines += [f"- {fmt_duration(n['elapsed_s']) + ' ' if n.get('elapsed_s') is not None else ''}"
                  f"{label}: {_first_line(n['text'], 300) if n['kind'] == 'review' else n['text']}" for n, label in shown]
        rest = len([n for n in notes if n["kind"] != "guard"]) - len(shown)
        if rest > 0:
            lines.append(f"- and {rest} more: run `herd status {slug}`")
    lines += ["", "</details>"]
    checks = [r["check"] for r in results if r["check"].strip()]
    fence = _ticks("\n".join(checks), least=3)
    lines += ["", "<details><summary>Reproduce: run from the repository root</summary>", "",
              fence + "bash"] + checks + [fence, "", "</details>"]
    return "\n".join(lines + foot) + "\n"


def pr_title(goal, slug, limit=72):
    """The goal's first line, cut at a word boundary to fit a PR list."""
    line = (str(goal).strip().splitlines() or [slug])[0].strip() or slug
    if len(line) <= limit:
        return line
    cut = line[:limit - 3].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "..."


def pr_wanted(root):
    """True when herd.toml has `[pr] open = true`."""
    return _toml_section(root, "pr").get("open") is True


def pr_args(args):
    """`herd pr` arguments as (slug arguments, yes, draft, milestone). Anything else is refused, so that no
    flag is ever silently ignored."""
    slugs, yes, draft, milestone, rest = [], False, False, None, iter(args)
    for a in rest:
        if a == "--yes":
            yes = True
        elif a == "--draft":
            draft = True
        elif a == "--milestone":
            name = next(rest, "")
            if not name.strip() or name.startswith("-"):
                raise ValueError("herd pr: `--milestone` needs a milestone name")
            if milestone not in (None, name):
                raise ValueError("herd pr: two different `--milestone` names; pass one")
            milestone = name
        elif a.startswith("-") or not a.strip() or slugs:
            raise ValueError(f"herd pr: unknown argument `{a}`; usage: {USAGE['pr'].split('   ')[0]}")
        else:
            slugs.append(a)
    return slugs, yes, draft, milestone


def _pr_command(root, slug, branch, existing, draft, milestone):
    """The `gh` call that creates the PR, or updates the open one."""
    extra = ["--milestone", milestone] if milestone else []
    if existing:
        return ["gh", "pr", "edit", branch, "--body-file", "-", *extra]
    base_file = _dir(root, slug) / "base"
    base = ["--base", base_file.read_text().strip()] if base_file.exists() else []
    return ["gh", "pr", "create", "--head", branch, *base, "--title", pr_title(load_task(root, slug)["goal"], slug),
            "--body-file", "-", *extra, *(["--draft"] if draft else [])]


def _pr_tail(root, url):
    """What the PR's description now has after Herd's footer line (such as `Closes #N`), kept by the next rewrite,
    and a warning when it could not be read. The last footer line counts: a check quoted above it may start the same."""
    try:
        p = subprocess.run(["gh", "pr", "view", url, "--json", "body", "-q", ".body"], cwd=root, capture_output=True,
                           encoding="utf-8", timeout=PR_REFRESH_S)
        if p.returncode:
            raise ValueError(f"`gh pr view` exit {p.returncode}: {p.stderr or p.stdout}")
    except (subprocess.TimeoutExpired, *STATE_ERRORS) as e:
        return "", ("warning: pull request description not read, so text after Herd's footer is not kept: "
                    f"{' '.join(str(e).split())[:300]}")
    lines = p.stdout.removesuffix("\n").split("\n")  # gh adds the one newline removed here
    last = max((i for i, line in enumerate(lines) if line.startswith(PR_FOOTER_START)), default=None)
    return ("" if last is None else "\n".join(lines[last + 1:])), None


def _keeping_tail(root, url, body):
    """`body` followed by the open PR's own lines, for `herd pr` and `herd done`."""
    tail, warning = _pr_tail(root, url)
    if warning:
        print(warning, file=sys.stderr)
    return body + tail


def _run_tool(root, cmd, timeout=None, **kw):
    """A `gh` or `git push` call of `herd pr`, bounded so it never hangs: a timeout is a ValueError."""
    try:
        return subprocess.run(cmd, cwd=root, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=timeout or PR_REFRESH_S, **kw)
    except subprocess.TimeoutExpired:
        raise ValueError(f"`{' '.join(cmd[:3])}` timed out after {timeout or PR_REFRESH_S}s") from None


def _back_to_draft(root, branch):
    """`gh pr edit` has no draft flag, so an open PR is turned into a draft with its own call."""
    p = _run_tool(root, ["gh", "pr", "ready", branch, "--undo"])
    if p.returncode:
        raise ValueError(f"`gh pr ready --undo` failed: {(p.stderr or p.stdout).strip()[-500:]}")


class CiBlocked(ValueError):
    """`herd pr` left the pull request a draft: a check failed, or the checks could not be read (issue #325)."""


CHECK_BUCKETS = ("pass", "fail", "cancel", "pending", "skipping")  # the `bucket` values of `gh pr checks --json`
CHECK_RED = ("fail", "cancel")


def _workflows(root):
    """True when the repository has workflow files: its checks may come, even before gh lists them."""
    d = Path(root) / ".github" / "workflows"
    return d.is_dir() and any(f.is_file() for f in d.iterdir())


def _checks(root, branch):
    """The checks of the PR's head, as `gh pr checks --json name,state,bucket` lists them. Only `bucket` decides:
    gh exits 8 while checks run and 1 for a failed one, so the exit code is not read. Empty output means no checks
    yet (gh prints nothing for a failure too). Any other shape raises ValueError."""
    try:
        p = subprocess.run(["gh", "pr", "checks", branch, "--json", "name,state,bucket"], cwd=root,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=PR_REFRESH_S)
    except subprocess.TimeoutExpired as e:
        raise ValueError("`gh pr checks` timed out") from e
    if not p.stdout.strip():
        return []
    try:
        rows = json.loads(p.stdout)
    except ValueError as e:
        raise ValueError(f"`gh pr checks` printed no JSON (exit {p.returncode})") from e
    if not isinstance(rows, list) or not all(
            isinstance(r, dict) and isinstance(r.get("name"), str) and r.get("bucket") in CHECK_BUCKETS for r in rows):
        raise ValueError(f"`gh pr checks` printed a check without a name or a known bucket (exit {p.returncode})")
    return rows


def _ci_verdict(root, branch):
    """(verdict, failed names): 'red' when a check failed or was cancelled, 'wait' while checks run or none is
    listed yet in a repository with workflows, else 'green' (also a repository without CI)."""
    rows = _checks(root, branch)
    if not rows:
        return ("wait", []) if _workflows(root) else ("green", [])
    failed = [r["name"] for r in rows if r["bucket"] in CHECK_RED]
    if failed:
        return "red", failed
    if any(r["bucket"] == "pending" for r in rows):
        return "wait", []
    return "green", []


def _is_draft(root, url):
    """True when gh says the open PR is a draft. Unknown counts as not a draft: the caller then turns it back."""
    try:
        p = _run_tool(root, ["gh", "pr", "view", url, "--json", "isDraft", "-q", ".isDraft"])
    except ValueError:
        return False
    return p.returncode == 0 and p.stdout.strip() == "true"


def _ready_gate(root, slug, branch, url, existing, created_draft):
    """A ready request marks the PR ready only when its checks are green (issue #325). Red or running: the PR is a
    draft (CiBlocked when red, a printed command when running). `created_draft`: the PR was just created as a draft."""
    try:
        verdict, failed = _ci_verdict(root, branch)
    except ValueError as e:
        verdict, failed = "unreadable", [str(e)]
    marker = _dir(root, slug) / "pr-ci-draft"  # Herd made this PR a draft for its checks: it makes it ready too
    if verdict == "green":
        if created_draft or (existing and marker.exists() and _is_draft(root, url)):
            p = _run_tool(root, ["gh", "pr", "ready", branch])
            if p.returncode:
                raise ValueError(f"`gh pr ready` failed: {(p.stderr or p.stdout).strip()[-500:]}")
        marker.unlink(missing_ok=True)
        return url
    if created_draft:
        marker.write_text(url + "\n")
    elif not existing or not _is_draft(root, url):
        _back_to_draft(root, branch)  # ready (created ready, or open and not a draft): keep it a draft
        marker.write_text(url + "\n")
    again = (f"once its checks are green, `herd pr {slug}` or the next `herd verify` marks it ready (by hand: "
             f"gh pr ready {branch})")
    if verdict == "wait":
        print(f"herd pr: checks still running; the pull request stays a draft; {again}", file=sys.stderr)
        return url
    if verdict == "red":
        raise CiBlocked(f"checks failed: {', '.join(failed)}; the pull request stays a draft ({url}). Fix them, "
                        f"run `herd pr {slug}` again; {again}")
    raise CiBlocked(f"checks could not be read ({failed[0]}); the pull request stays a draft ({url}). "
                    f"Run `herd pr {slug}` again")


def _settle(root, slug, branch, url, existing, draft, created_draft):
    """The PR's draft state after `herd pr`: a draft request turns an open PR back into a draft; a ready request
    goes through the gate (issue #325)."""
    if not draft:
        return _ready_gate(root, slug, branch, url, existing, created_draft)
    (_dir(root, slug) / "pr-ci-draft").unlink(missing_ok=True)  # a draft asked for stays one
    if existing:
        _back_to_draft(root, branch)
    return url


def open_pr(root, slug, yes=False, draft=False, milestone=None):
    """Push the task's own branch and open or update its PR with the evidence. Opt-in; no other branch.
    `draft` and `milestone` only ever add: without them an existing PR keeps its own. A ready request (no `draft`)
    is marked ready only when its checks are green: see _ready_gate (issue #325)."""
    if not (yes or pr_wanted(root)):
        raise ValueError("herd pr is opt-in: set `[pr] open = true` in herd.toml, or pass --yes when the request "
                         "asks for a pull request")
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").decode().strip()
    want = task_branch_name(root, slug)
    if branch != want:
        raise ValueError(f"herd pr pushes only the task's branch {want}; this is `{branch or 'no branch'}`")
    if _git(root, "status", "--porcelain", "--", *OWN_FILES).strip():
        raise ValueError("herd pr needs a clean working tree: commit the work, then run `herd pr`, "
                         "so the pull request contains exactly the code the evidence is about")
    if not shutil.which("gh"):
        raise ValueError("herd pr needs the GitHub CLI `gh` on PATH")
    ev = load_evidence(root, slug)
    if ev is not None and not _stale(root, slug, ev):
        refresh_head(root, slug, ev)
    body = pr_body(root, slug)
    p = _run_tool(root, ["git", "push", "-u", "origin", branch], timeout=PR_PUSH_S)
    if p.returncode:
        raise ValueError(f"git push failed: {p.stderr.strip()[-500:]}")
    view = _run_tool(root, ["gh", "pr", "view", branch, "--json", "url,state", "-q", 'select(.state == "OPEN") | .url'])
    url = view.stdout.strip() if view.returncode == 0 else ""  # empty unless an open PR exists
    existing = bool(url)
    body = _keeping_tail(root, url, body) if existing else body
    # a new PR in a repository with workflows starts as a draft: it is marked ready only once its checks are green
    created_draft = not draft and not existing and _workflows(root)
    cmd = _pr_command(root, slug, branch, existing, draft or created_draft, milestone)
    p = _run_tool(root, cmd, input=body)
    if p.returncode:
        raise ValueError(f"`{' '.join(cmd[:3])}` failed: {(p.stderr or p.stdout).strip()[-500:]}")
    url = url or (p.stdout.strip().splitlines() or [""])[-1]
    if not url:
        raise ValueError(f"`{' '.join(cmd[:3])}` printed no pull request URL")
    (_dir(root, slug) / "pr").write_text(url + "\n")  # `herd done` refreshes this PR's description
    return _settle(root, slug, branch, url, existing, draft, created_draft)


def refresh_pr(root, slug):
    """After `herd verify`: rewrite the recorded PR's description from the evidence. Body only: no push, title, draft
    or milestone. Text after Herd's footer line stays. It never changes verify's exit code: a problem is one warning line."""
    record = _dir(root, slug) / "pr"
    if not record.exists() or not shutil.which("gh"):
        return
    try:
        url = record.read_text().strip()
        if not PR_URL.fullmatch(url):  # empty would make gh edit the current branch's PR, a leading `-` is a flag
            raise ValueError(f"{record.relative_to(root)} does not hold one pull request URL")
        ev = load_evidence(root, slug)
        if ev is not None and not _stale(root, slug, ev):
            refresh_head(root, slug, ev)  # an unchanged tree committed since: name the commit that holds it
        body = pr_body(root, slug)
        tail, warning = _pr_tail(root, url)
        p = subprocess.run(["gh", "pr", "edit", url, "--body-file", "-"], cwd=root, input=body + tail,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=PR_REFRESH_S)
        if p.returncode:
            raise ValueError(f"`gh pr edit` exit {p.returncode}: {p.stderr or p.stdout}")
    except (subprocess.TimeoutExpired, *STATE_ERRORS) as e:
        print(f"warning: pull request description not refreshed: {' '.join(str(e).split())[:300]}", file=sys.stderr)
        return
    if warning:  # only when the edit worked: a failed one has its own single line
        print(warning, file=sys.stderr)
    print("pr: description refreshed")
    ready_when_green(root, slug, url)


def ready_when_green(root, slug, url):
    """After `herd verify`: a PR that `herd pr` made a draft for red or running checks is marked ready once they are
    all green. Never fails verify: a problem is one warning line, and the PR stays a draft."""
    marker = _dir(root, slug) / "pr-ci-draft"
    if not marker.exists() or marker.read_text().strip() != url:
        return
    try:
        branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").decode().strip()
        if branch != task_branch_name(root, slug) or _ci_verdict(root, branch)[0] != "green":
            return
        if _is_draft(root, url):
            p = _run_tool(root, ["gh", "pr", "ready", url])
            if p.returncode:
                raise ValueError(f"`gh pr ready` exit {p.returncode}: {p.stderr or p.stdout}")
            print("pr: checks are green, marked ready for review")
        marker.unlink(missing_ok=True)
    except (subprocess.TimeoutExpired, *STATE_ERRORS) as e:
        print(f"warning: pull request not marked ready: {' '.join(str(e).split())[:300]}", file=sys.stderr)


# ---- lint hook ------------------------------------------------------------

def _hook_input(raw=None):
    """A hook's JSON object from stdin (or raw, read by a fast path): {} for a terminal, empty or bad input."""
    try:
        raw = raw if raw is not None else (sys.stdin.read() if not sys.stdin.isatty() else "")
        hook = json.loads(raw) if raw.strip() else {}
    except (ValueError, RecursionError):  # not JSON, not UTF-8, or nested too deep
        hook = {}
    return hook if isinstance(hook, dict) else {}


def lint(hook):
    """PostToolUse hook: run the project's per-file lint after an edit.

    Non-blocking: failures come back as additionalContext. Opt-in via [lint] in herd.toml,
    and only while a Herd task is active.
    """
    cwd = Path(hook["cwd"] if isinstance(hook.get("cwd"), (str, Path)) and hook["cwd"] else Path.cwd())
    inp = hook.get("tool_input") if isinstance(hook.get("tool_input"), dict) else {}
    if hook.get("tool_name") == "apply_patch" and isinstance(inp.get("command"), str):
        return _lint_patch(cwd, inp["command"])
    fp = inp.get("file_path")
    if not isinstance(fp, str) or not fp or not active_slug(cwd):
        return None
    try:
        rel = Path(fp).resolve().relative_to(cwd.resolve())
    except (ValueError, OSError):
        return None
    cfg = _toml_section(cwd, "lint")
    if not isinstance(cfg.get("command"), str):
        return None
    globs = cfg.get("globs", ["**/*"])
    globs = [globs] if isinstance(globs, str) else [g for g in globs if isinstance(g, str)] if isinstance(globs, list) else []
    if not any(herd_triage.glob_match(rel.as_posix(), g) for g in globs):
        return None
    cmd = cfg["command"].replace("{file}", shlex.quote(rel.as_posix()))
    code, out = run_check(cwd, cmd, _timeout(cfg.get("timeout_s"), LINT_TIMEOUT))
    if code == 0:
        return None
    head = f"Herd lint for {rel}: {out}" if code is None else f"Herd lint failed for {rel} (exit {code}):\n{out}"
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": head}}


def _lint_patch(cwd, patch):
    feedback = []
    for path in dict.fromkeys(_patch_targets(patch)):
        file = cwd / path
        if file.is_file():
            result = lint({"cwd": cwd, "tool_input": {"file_path": str(file.resolve())}})
            if result:
                feedback.append(result["hookSpecificOutput"]["additionalContext"])
    if feedback:
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "\n".join(feedback)}}
    return None


def suggest_lint(root):
    """A [lint] block for herd.toml from the detected project type, for the human to paste."""
    found = [d["type"] for d in herd_detect.detect(root) if d["type"] in PER_FILE_LINT]
    if not found:
        return "no per-file lint command is known for this project; set one yourself in herd.toml"
    cmd, globs = PER_FILE_LINT[found[0]]
    lines = ["[lint]", f'command = "{cmd}"', f"globs = {globs}", f"timeout_s = {LINT_TIMEOUT}"]
    for t in found[1:]:
        lines.append(f'# also {t}: command = "{PER_FILE_LINT[t][0]}"  (one command per [lint]; pick by globs)')
    return "\n".join(lines)


# ---- stop record ----------------------------------------------------------

STATE_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError)  # unreadable or wrong shape


def write_stop(root, slug, detail=""):
    """Write stopped.json for `herd cancel`: what was left (problems, evidence) and when. A cancelled task never
    resumes, so the next step is always to start a new task. Unreadable state is recorded, never raised."""
    d = _dir(root, slug)
    ev, probs = None, []
    try:
        ev = load_evidence(root, slug)
        if ev is not None and not isinstance(ev, dict):
            raise ValueError("not a JSON object")
    except STATE_ERRORS as e:
        ev, probs = None, [f"evidence.json is unreadable: {e}"]
    try:
        load_notes(root, slug)
    except STATE_ERRORS as e:
        probs.append(f"notes.jsonl is unreadable: {e}")
    if not probs:
        try:
            probs = problems(root, slug)
        except STATE_ERRORS as e:  # valid JSON of the wrong shape, a deleted task.toml
            probs = [f"a state file is unreadable or has the wrong shape: {e!r}"]
    try:  # kept when only notes.jsonl is bad
        evidence = {"verified_at": ev["at"], "sha": ev["head"], "stale": _stale(root, slug, ev)} if ev else None
    except STATE_ERRORS:
        evidence = None
    try:
        elapsed = _secs((d / "started").read_text().strip(), now())
    except (OSError, ValueError):  # missing or hand-edited: the rest of the record still counts
        elapsed = None
    rec = {"at": now(), "reason": "cancelled", "detail": detail, "problems": probs, "evidence": evidence,
           "elapsed_s": elapsed, "resumable": False, "next": "start a new task"}
    (d / "stopped.json").write_text(json.dumps(rec, indent=2) + "\n")
    return rec


def load_stop(root, slug):
    """The stop record, or None when there is none or it is unreadable."""
    return _state(_dir(root, slug) / "stopped.json", None)


def stop_line(rec):
    """`Stopped before: <reason> at <at>`."""
    return f"Stopped before: {rec.get('reason')} at {rec.get('at')}"


# ---- guard hook -----------------------------------------------------------

# Herd's state files, written only by the herd CLI: the design's list (G3), plus `started`,
# `request.md` (the human's words) and `.herd/active` (removing it switches the guard off). task.toml is the agent's.
GUARD_STATE = ("evidence.json", "notes.jsonl", "start.json", "red.json", "frozen.json", "green.json", "fails.json",
               "stopped.json", "cancelled", "started", "request.md", "base", "branch", "pr",
               "design.json", "review.json", "owned.json", "evidence.md",  # evidence.md: written by `herd done` (#382)
               "judged-tests.json",  # why a changed test's original fails, and the herd-judge's verdicts
               "red-tests.json", "counter.json",  # red-run test copies (#420), `herd verify --counter` (#422)
               "supervise.json", "acceptance.json",  # written by `herd supervise` (#385, #386)
               "stops.jsonl", "done-refused", "regression.json",
               "pr-ci-draft")  # a draft for red CI; the Stop hook's record and what it reads (#383)
# the design's list, with .env and .env.* in every folder (a monorepo keeps apps/web/.env) and .git itself
GUARD_PATHS = ("**/.env", "**/.env.*", "**/*.pem", "**/*.key", "**/id_rsa*", ".git", ".git/**")  # herd.toml only adds
ENV_TEMPLATES = ("**/.env.example", "**/.env.sample", "**/.env.template", "**/.env.dist")  # committed, no secrets
# the design's list (A3), plus `git branch -d -f` (the same as -D), and other ways to discard work: `git checkout .`
# and `-f`, `git stash drop` and `clear`, `git switch -f` and `--discard-changes`
GUARD_COMMANDS = ("git push", "git reset --hard", "git clean -f", "git branch -D", "git branch -d -f",
                  "git checkout -- .", "git checkout .", "git checkout -f", "git restore .", "git commit --no-verify",
                  "git stash drop", "git stash clear", "git switch -f", "git switch --discard-changes",
                  "gh pr merge", "gh repo delete", "rm -rf /", "rm -rf ~", "rm -rf .")
UNSTAGE = ({"--staged", "-S"}, {"--worktree", "-W"})  # `git restore --staged .` only unstages: allowed
GUARD_WHY = {"git push": "Use `herd pr` to publish (`herd pr --draft` for a draft PR, `--milestone NAME` "
                         "for its milestone), or ask the human one question and stop.",
             "gh pr merge": "Herd never merges: a human merges after reading the evidence."}
GLOBAL_OPTS = {"git": ("-C", "-c", "--git-dir", "--work-tree", "--namespace"),  # options before the subcommand
               "gh": ("-R", "--repo", "--hostname")}                         # that take a value
FLAG_ALIAS = {"f": ("--force",), "r": ("--recursive",), "n": ("--no-verify",), "d": ("--delete",)}
SHORT = re.compile(r"-[A-Za-z]+")
# commands that run the command after them, with their options that take a value
WRAPPERS = {"env": ("-u", "-C", "-S", "--unset", "--chdir", "--split-string"),
            "sudo": ("-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "--user", "--group", "--chdir"),
            "command": (), "builtin": (), "time": (), "nohup": (), "exec": ("-a",), "nice": ("-n",),
            "stdbuf": ("-i", "-o", "-e"),
            "timeout": ("-s", "-k", "--signal", "--kill-after"),  # then a duration
            "xargs": ("-n", "-I", "-P", "-L", "-d", "-s", "-E", "-a")}
GUARD_MAX_CHARS = 200_000  # a longer command (heredoc bodies aside) is denied during a task: see guard
HOOK_COMMANDS = ("preinit", "guard", "design-hook")  # Claude Code runs these; the agent never needs to
KEYWORDS = ("if", "then", "do", "else", "elif", "while", "until", "!", "{", "}")
SEPARATORS = {"&&", "||", ";", ";;", "|", "|&", "&", "(", ")"}
GLUED = re.compile(r"[();&|]+|[<>]\(")  # shlex glues `);` and `)&&`; `<(`, `>(` start a process substitution
REDIRECT = re.compile(r"\d*(?:>|>>|>\||&>|&>>)")
INPUT = ("<", "<<", "<<<")  # the word after one of these is read, not written
VALUE_FLAGS = ("-m", "-F", "-C", "-c", "--message", "--file", "--author", "--date")  # their value is not a flag
DRY_RUN = {"--help", "-h", "--dry-run"}
HEREDOC = re.compile(r"(?<!<)<<-?\s*\\?(['\"]?)([A-Za-z_][\w.-]*)\1")

# ---- rule groups (issue #241): every gating refusal, named once. `herd rules` lists them.
RULE_GROUPS = {
    "evidence": "the evidence exists and is fresh",
    "red-first": "the checks failed before any code, and the record of it is kept",
    "human-criteria": "the human's criteria stay as the human wrote them",
    "attacks": "the standard adversarial pass is logged and run",
    "second-look": "the design is answered in ANSWERS.md and made on the design model",
    "owned-cases": "the owned cases frozen at the first verify change only with a logged reason",
    "guard": "the guard hook denies edits and commands that break Herd's rules during a task, and edits made after /herd:run before `herd init`",
    "commit": "herd done needs the work committed when pull requests are on",
    "fix-route": "the fix route: a small change, and a first verify with a failing and a passing check",
    "docs-route": "the docs route: only documentation changes",
    "request-spec": "every behaviour the request states under a Behaviour, Exact output or Requirements heading has a criterion with its own check",
}
RULES = (
    ("no-evidence", "evidence", "no evidence yet: `herd verify` has not run"),
    ("stale-evidence", "evidence", "the evidence is older than the workspace or task.toml"),
    ("criterion-failing", "evidence", "a criterion's check fails"),
    ("checks-changed-work", "evidence", "a check or attack changed a work file while verify ran (issue #413)"),
    ("zero-tests", "evidence", "a criterion's check passed but ran zero tests or skipped every test (issue #410)"),
    ("none-proven", "evidence", "no criterion has a check that ran and passed (issue #410)"),
    ("passes-without-change", "evidence", "at high risk (or C1 on the fix route), `herd verify --counter` found a "
     "check that passes with the task's code put back (issue #422)"),
    ("flaky-check", "evidence", "a criterion's check passed and failed on the same work, with no note giving the "
     "cause (issue #421)"),
    ("fixed-check-failing", "evidence", "the check of a `herd note --fixed` fails: the fixed bug is back (issue "
     "#423)"),
    ("declared-check-failing", "evidence", "the typecheck or build herd.toml [environment] declares fails (issue "
     "#428)"),
    ("regression", "evidence", "a previously passing suite test regressed or its baseline is unavailable"),
    ("added-tests-failing", "evidence", "an added or changed test file has a failing test (issue #311)"),
    ("existing-tests-changed", "evidence", "an existing test's checks were removed, changed or skipped with no "
     "`test-change` note that explains each changed test in the request's words, or a test written before red was, with no herd-judge verdict that the "
     "test was wrong"),
    ("red-files-lost", "red-first", "red.json, frozen.json or start.json is missing or unreadable"),
    ("red-not-proven", "red-first", "code or a git stash changed before the first verify, or start.json is missing"),
    ("red-not-met", "red-first", "`herd verify --red`: a check passes, runs zero tests, or none has a check"),
    ("quick-red-unproven", "red-first", "a quick task's passing check did not fail at the first verify, or changed after it (issue #411)"),
    ("red-code-before", "red-first", "`herd verify --red`: code already existed before the first verify"),
    ("human-criterion-changed", "human-criteria", "a human criterion was removed or changed after the first verify"),
    ("human-check-changed", "human-criteria", "the check of a human criterion changed after the first verify"),
    ("human-not-verbatim", "human-criteria", "a human criterion is not a verbatim quote of the request"),
    ("request-criterion-missing", "human-criteria", "a success criterion the request lists has no human criterion"),
    ("human-criterion-none", "human-criteria", "a request is recorded and no criterion is a human one (not the quick route)"),
    ("human-check-shared", "human-criteria", "two human criteria share one check command"),
    ("open-limits-human", "human-criteria", "an open note says it leaves a human criterion partly unmet (`--limits`)"),
    ("attack-incomplete", "attacks", "a standard attack has no passing command and is not n/a"),
    ("program-missing", "attacks", "an attack lacks the program run its route requires (--expect or --refuses)"),
    ("first-verify-attacks", "attacks", "the first verify: standard attacks have no note"),
    ("answers-missing", "second-look", "ANSWERS.md is missing or empty"),
    ("design-wrong-model", "second-look", "the design was made on a model other than the design model"),
    ("design-stopped", "second-look", "the herd-designer stopped without ANSWERS.md"),
    ("design-missing", "second-look", "no design from a herd-designer, and this session is not on the design model"),
    ("owned-cases-guard", "owned-cases", "the guard denies an edit to owned cases frozen at the first verify"),
    ("guard-herd-state", "guard", "Herd's own state files are written by the herd CLI only"),
    ("guard-session-log", "guard", "a Claude Code session log is read or written"),
    ("guard-herd-plugin", "guard", "the installed Herd plugin is edited"),
    ("guard-hook-command", "guard", "a herd hook command (preinit, guard, design-hook) is run by hand"),
    ("guard-command", "guard", "a command the guard forbids (git push, reset --hard, gh pr merge and the rest)"),
    ("guard-human-check", "guard", "an edit tool changes the check of a frozen human criterion in task.toml"),
    ("guard-protected-path", "guard", "a protected path (.env, keys, .git, or [guard] protected_paths)"),
    ("guard-init-first", "guard", "an edit in the project (edit tools or a shell write) after /herd:run before `herd init` or `herd reopen` ran"),
    ("guard-done-final", "guard", "an edit in the project after this /herd:run session's `herd done`, before `herd reopen`"),
    ("done-uncommitted", "commit", "`herd done` with uncommitted work while pull requests are on"),
    ("fix-diff-limit", "fix-route", "a fix task changed more code files or added more lines than FIX_LIMIT, or its size is unknown"),
    ("fix-red-failed", "fix-route", "a fix task's first verify had no failing check"),
    ("fix-red-passed", "fix-route", "a fix task's first verify had no passing check"),
    ("red-broken-check", "red-first", "the first verify: a failing check could not run at all (a missing command or "
     "module, a permission error), so its failure says nothing about the code"),
    ("docs-not-prose", "docs-route", "a docs task changed a file that is not documentation, or its changes cannot be told"),
    ("docs-red-failed", "docs-route", "a docs task's first verify had no failing check"),
    ("request-spec-missing", "request-spec", "a behaviour the request states has no criterion quoting it"),
    ("request-spec-shared", "request-spec", "two stated behaviours are quoted by criteria that run the same checks"),
)


def rule_on(rule_id):
    """False only in a benchmark run (HERD_BENCH_RUN=1) whose HERD_BENCH_RULES_OFF names the group of rule_id: that
    refusal does not fire. Read at call time. An unknown group changes nothing, so a hook never breaks a session."""
    if os.environ.get("HERD_BENCH_RUN") != "1":
        return True
    off = os.environ.get("HERD_BENCH_RULES_OFF")
    return not (off and any(r == rule_id and g == off for r, g, _ in RULES))


def rules_command(args):
    """`herd rules`: the refusals by group, or with --names the group names. The switch is shown in a benchmark run."""
    if args not in ([], ["--names"]):
        print(f"herd: `herd rules` takes no argument or --names, not `{' '.join(args)[:40]}`", file=sys.stderr)
        return 1
    if args:
        print("\n".join(RULE_GROUPS))
        return 0
    for group, meaning in RULE_GROUPS.items():
        print(f"{group}: {meaning}")
        for rid, g, what in RULES:
            if g == group:
                print(f"  - {rid}: {what}")
    print(f"{len(RULES)} refusals in {len(RULE_GROUPS)} groups")
    if os.environ.get("HERD_BENCH_RUN") == "1" and os.environ.get("HERD_BENCH_RULES_OFF"):
        off = os.environ["HERD_BENCH_RULES_OFF"]
        if off in RULE_GROUPS:
            print(f"switch: {off} is off (benchmark run)")
        else:
            print(f"switch ignored: unknown group {off}")
    return 0


def guard_root(hook):
    """The folder of the active task the hook belongs to, as a Path, or None (see _active_root)."""
    found = _active_root(hook)
    return Path(found) if found else None


def guard_config(root):
    """(protected path globs, denied commands): the built-in ones plus herd.toml's `[guard]` additions."""
    cfg = _toml_section(root, "guard")

    def extra(key):
        v = cfg.get(key)
        return [x.strip() for x in v if isinstance(x, str) and x.strip()] if isinstance(v, list) else []
    return list(GUARD_PATHS) + extra("protected_paths"), list(GUARD_COMMANDS) + extra("deny_commands")


def _shell_text(command):  # noqa: C901
    """The command without what the shell never runs: `#` comments (a `#` that starts a word outside quotes and
    substitutions, to the end of its line) and heredoc bodies (text such as a commit message). One pass that keeps
    a stack of quotes, `$(...)` and parentheses, so quotes nested in "$(...)" and `<<` in arithmetic are not
    misread. It fails closed: a heredoc whose closing line never comes keeps its body, so the body is checked."""
    out, stack, pending, i, n, escaped = [], [], [], 0, len(command), -1
    while i < n:
        c, top = command[i], stack[-1] if stack else None
        if c == "\n" and top in (None, "$(") and pending:  # a line that started heredocs ends: skip their bodies
            out.append(c)
            i += 1
            for word in pending:
                end = re.search(r"^[ \t]*" + re.escape(word) + r"[ \t]*$", command[i:], re.M)
                if not end:  # never closed: keep the rest as commands
                    break
                i += end.end() + 1
            pending = []
            continue
        if c == "\\" and top != "'" and i + 1 < n:  # an escaped character is part of a word
            out.append(command[i:i + 2])
            i += 2
            escaped = i
            continue
        two = command[i:i + 2]
        if top in ("'", "$'"):
            if c == "'":
                stack.pop()
        elif top == '"':
            if c == '"':
                stack.pop()
            elif two == "$(":
                stack.append("$(")
                out.append(two)
                i += 2
                continue
        elif two in ("$(", "$'"):
            stack.append(two)
            out.append(two)
            i += 2
            continue
        elif c in "('\"":
            stack.append(c)
        elif c == ")" and top in ("(", "$("):
            stack.pop()
        elif c == "#" and top is None and (i == 0 or command[i - 1] in " \t\n;&|()") and escaped != i:
            end = command.find("\n", i)
            i = n if end < 0 else end
            continue
        elif c == "<" and top in (None, "$(") and (m := HEREDOC.match(command, i)):
            pending.append(m.group(2))
            out.append(m.group(0))
            i = m.end()
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _segments(command, depth=0):
    """The simple commands of a shell line, as word lists: split at && || ; | & ( ) ` and newlines, outside quotes.
    Heredoc bodies are dropped; leading keywords (if, then, do, !, {), `VAR=x` and wrappers (env, sudo, command,
    time, nohup, exec, with their options) are seen through."""
    plain = _shell_text(command)
    text = plain.replace("\\\n", " ").replace("\n", " ; ").replace("`", " ; ")
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""  # _shell_text took the comments out: a # left is inside a word or quotes
        words = list(lex)
    except ValueError:  # an unbalanced quote: split the raw text, best effort
        words = [w.strip("\"'") for w in re.sub(r"(&&|\|\||[;|&()])", r" \1 ", text).split()]
    out, cur = [], []
    for w in words + [";"]:
        if w not in SEPARATORS and not GLUED.fullmatch(w):
            cur.append(w)
            continue
        while cur:
            if cur[0] in KEYWORDS or re.fullmatch(r"[A-Za-z_]\w*=.*", cur[0]):
                cur = cur[1:]
            elif cur[0] in WRAPPERS:
                wrapper, takes = cur[0], WRAPPERS[cur[0]]
                cur = cur[1:]
                while cur and cur[0].startswith("-"):
                    cur = cur[2:] if cur[0] in takes else cur[1:]
                cur = cur[1:] if wrapper == "timeout" else cur
            else:
                break
        if cur:
            out.append(cur)
        cur = []
    if depth > 30:  # no real command nests `$(...)` this deep; a crafted one would take seconds per level
        raise RecursionError("command substitutions nested too deep")
    return out + [seg for body in _substitutions(plain) for seg in _segments(body, depth + 1)]


def _substitutions(text):
    """The bodies of the outermost `$(...)` in text, which run inside double quotes too, then of backticks. Quotes
    and nested parentheses inside are skipped, so a quoted `)` does not end the body; an unclosed `$(` runs to the
    end (fails closed). A `$(` inside single quotes is checked too: over-denies, never under-denies."""
    out, i, n = [], 0, len(text)
    while (i := text.find("$(", i)) >= 0:
        depth, j, quote = 1, i + 2, None
        while j < n and depth:
            c = text[j]
            if c == "\\" and quote != "'":
                j += 1
            elif quote:
                quote = None if c == quote else quote
            elif c in "'\"":
                quote = c
            elif c in "()":
                depth += 1 if c == "(" else -1
            j += 1
        out.append(text[i + 2:j - 1 if not depth else j])
        i = j
    # Consume escape pairs together so only an odd backslash count quotes a backtick.
    # Inside a substitution Bash removes one escape layer before parsing nested commands.
    start = None
    for match in re.finditer(r"\\.|`", text, re.S):
        if match[0] == "`":
            if start is None:
                start = match.end()
            else:
                out.append(re.sub(r"\\([\\$`])", r"\1", text[start:match.start()]))
                start = None
    return out


def _target_hit(token, arg, cwd):
    """An rm or git argument names / (token "/"), the home folder ("~"), or the folder the command runs in or one
    above it ("."), in any spelling: `/.`, `$HOME`, `~/`, `*`, `.*`, `..`, an absolute path."""
    if not arg:  # rm -rf '' removes nothing
        return False
    arg = re.sub(r"^\$\{?HOME\}?", "~", arg)
    arg = re.sub(r"(^|/)\.?\*/?$", r"\1", arg) or "."
    path = os.path.normpath(os.path.join(cwd, os.path.expanduser(arg)))
    if token == "/":
        return path == "/"
    if token == "~":
        return path == os.path.normpath(os.path.expanduser("~"))
    here = os.path.normpath(cwd)
    return path != "/" and (here == path or here.startswith(path.rstrip("/") + "/"))


def _has(token, args, cwd):
    """The rule token is among the arguments: exactly; as a short flag in any cluster (-xfd has f) or its long
    spelling (--force), including a unique prefix git accepts (--forc); for / ~ and ., in any spelling."""
    if token in (args[:args.index("--")] if "--" in args and token.startswith("-") and token != "--" else args):
        return True
    if token in ("/", "~", "."):
        return any(_target_hit(token, a, cwd) for a in args if not a.startswith("-"))
    if not token.startswith("-"):
        return False
    flags = args[:args.index("--")] if "--" in args else args  # after `--` come paths, not flags
    clusters = [a for a in flags if SHORT.fullmatch(a)]
    longs = [a.split("=", 1)[0] for a in flags if a.startswith("--") and len(a) > 2]  # git takes --f for --force

    def long_hit(name):
        return any(a == name or name.startswith(a) for a in longs)
    if SHORT.fullmatch(token) and len(token) <= 3:
        return all(any(c in a or (c == "r" and "R" in a) for a in clusters)
                   or any(long_hit(n) for n in FLAG_ALIAS.get(c, ())) for c in token[1:])
    letter = next((c for c, names in FLAG_ALIAS.items() if token in names), None)
    return long_hit(token) or bool(letter and any(letter in a for a in clusters))


def _git_sub(words):
    """git's subcommand in a simple command (after its global options), or None."""
    if Path(words[0]).name != "git":
        return None
    rest = iter(words[1:])
    for w in rest:
        if w in GLOBAL_OPTS["git"]:
            next(rest, None)
        elif not w.startswith("-"):
            return w
    return None


def _rule_hit(rule, words, cwd):
    """A denied command (`git clean -f`) matches a simple command: same program, the same subcommands first
    (after git's or gh's global options), then each other rule token anywhere after them."""
    r = rule.split()
    if not r or not words:
        return False
    same = os.path.normpath(words[0]) == os.path.normpath(r[0]) if "/" in r[0] else Path(words[0]).name == r[0]
    if not same:
        return False
    args = [a for i, a in enumerate(words[1:]) if not (i and words[i] in VALUE_FLAGS + GLOBAL_OPTS.get(r[0], ()))]
    n = next((i for i, t in enumerate(r[1:]) if not re.fullmatch(r"[a-z][\w-]*", t)), len(r) - 1)
    places = [i for i, a in enumerate(args) if not a.startswith("-")][:n]  # the subcommands, between options
    if [args[i] for i in places] != r[1:1 + n]:
        return False
    rest = [a for i, a in enumerate(args) if i not in places]
    return all(_has(t, rest, cwd) for t in r[1 + n:])


FIND_WRITES = ("rm", "mv", "cp", "tee", "sed", "perl", "truncate", "shred", "unlink", "chmod", "ln", "install")


def _written(words, cwd=None):  # noqa: C901 - one branch per command
    """Paths a simple command writes, moves, deletes or makes read-only: redirection targets, the arguments of tee,
    mv, rm, unlink, shred, touch, truncate, chmod, chown, chgrp, sed -i, perl -i and git rm, the last argument of cp,
    ln, install and rsync (or their -t folder), patch's file, the start folders of find -delete or -exec rm (and their
    .herd when a -name may match Herd's state), and dd of=. Words read
    from (< << <<<) are not written."""
    targets = {i + 1 for i, w in enumerate(words) if REDIRECT.fullmatch(w)}
    read = {i + 1 for i, w in enumerate(words) if w in INPUT}
    out = [words[i] for i in sorted(targets) if i < len(words)]
    words_in = [w for i, w in enumerate(words) if i and i not in targets | read and not REDIRECT.fullmatch(w)
                and w not in INPUT]
    args = [w for w in words_in if not w.startswith("-")]
    name = Path(words[0]).name
    out += [w[3:] for w in words[1:] if w.startswith("of=")]  # dd
    if name == "chmod":  # a read-only state file would stop the CLI writing it; a mode may start with - (-w)
        ops = [w for w in words_in if not re.fullmatch(r"-[RfvchHLP]+|--[a-z-]+(=.*)?", w)]
        out += ops if any(w.startswith("--reference") for w in words_in) else ops[1:]
    elif name in ("chown", "chgrp"):
        out += args[1:]
    elif name in ("ln", "install", "rsync") and len(args) > 1:
        out.append(args[-1])
    elif name == "git" and args[:1] == ["rm"] and "--cached" not in words:  # --cached only untracks
        out += args[1:]
    elif name == "find" and ("-delete" in words or any(  # find -delete, find -exec rm: its start folders
            w in ("-exec", "-execdir", "-ok") and Path(n).name in FIND_WRITES for w, n in zip(words, words[1:]))):
        starts = list(itertools.takewhile(lambda w: not w.startswith(("-", "(", "!")), words[1:])) or ["."]
        names = [n for w, n in zip(words, words[1:]) if w in ("-name", "-iname", "-path", "-ipath", "-wholename")]
        reach = not names or any(fnmatch.fnmatch(x, n.split("/")[-1] or "*") for n in names  # it may reach Herd's
                                 for x in (".herd", "active", "tasks") + GUARD_STATE)  # state below a start folder
        out += starts + [h for x in starts if reach and os.path.isdir(os.path.join(cwd or "", h := os.path.join(x, ".herd")))]
    elif name == "patch" and args:
        out.append(args[0])
    if name in ("cp", "mv", "ln", "install"):  # -t DIR, --target-directory=DIR
        out += [words[i + 1] for i, w in enumerate(words[:-1]) if w in ("-t", "--target-directory")]
        out += [w.split("=", 1)[1] for w in words if w.startswith("--target-directory=")]
    in_place = any(w.startswith(("-i", "--in-place")) or SHORT.fullmatch(w) and "i" in w for w in words[1:])
    if name in ("tee", "mv", "rm", "unlink", "shred", "touch", "truncate") or (name == "sed" and in_place):
        out += args
    elif name == "perl" and in_place:  # perl -pi -e 'script' FILES: the script is not a file
        out += [w for i, w in enumerate(words[1:], 1) if not w.startswith("-") and words[i - 1] not in ("-e", "-E")]
    elif name == "cp" and args:
        out.append(args[-1])
    return out


def _owned_guarded(task_dir):
    """The owned folder is guarded once owned.json exists, unless an owned-changed note is not yet re-frozen (D1: the
    note opens the guard until the next full verify). Removing owned.json is guarded too (GUARD_STATE)."""
    path = Path(task_dir) / "owned.json"
    if not path.exists():
        return False
    frozen = _state(path, None)
    if not _owned_ok(frozen):
        return True
    try:
        lines = (Path(task_dir) / "notes.jsonl").read_text().splitlines()
    except OSError:
        lines = []
    logged = 0
    for line in lines:
        try:
            logged += json.loads(line).get("kind") == "owned-changed"
        except (ValueError, AttributeError):
            continue
    return logged <= frozen["changes"]


def _braces(word):
    """The words a shell brace list makes: `a{b,c}` is `ab` and `ac` (nested lists too); other words stay one."""
    m = re.search(r"\{([^{}]*,[^{}]*)\}", word)
    if not m:
        return [word]
    return [w for part in m.group(1).split(",") for w in _braces(word[:m.start()] + part + word[m.end():])]


def _protected(root, cwd, path, globs):
    """(rule, reason) when path, or a path its shell glob or brace list expands to (`rm .h*/active`,
    `.herd/{active,x}`), is protected: see _protected_path. A path holding a NUL byte cannot be written."""
    if "\0" in path:
        return None
    found = [path]
    if re.search(r"[*?\[{]", path):
        found = [p for b in _braces(path) for p in (glob.glob(os.path.join(cwd, os.path.expanduser(b)),
                                                              include_hidden=True) or [b])]
    return next((h for p in found if (h := _protected_path(root, cwd, p, globs))), None)


def _protected_path(root, cwd, path, globs):
    """(rule, reason) when path is one of Herd's state files or folders, or matches a protected glob. Symlinks are
    followed and case is ignored, since a case-insensitive disk writes `.ENV` to `.env`."""
    full = Path(os.path.realpath(os.path.join(cwd, os.path.expanduser(path))))
    parts = [p.lower() for p in full.parts]
    if ".herd" in parts:
        at = len(parts) - parts[::-1].index(".herd")
        rest = full.parts[at:]
        low = [p.lower() for p in rest]
        if (len(low) >= 3 and low[0] == "tasks" and low[2] == "owned" and _owned_guarded(Path(*full.parts[:at + 2]))
                and rule_on("owned-cases-guard")):
            return "owned cases", (f"Herd guard: `{'/'.join(rest)}` is the task's owned cases, frozen at the first herd "
                                   "verify: a change needs `herd note --owned-changed \"<reason>\"`. Ask the human "
                                   "one question and stop.")
        state = (len(low) < 2 and (not low or fnmatch.fnmatchcase("active", low[0]) or low[0] == "tasks")
                 or low[0] == "tasks" and (len(low) == 2 or len(low) >= 3 and any(
                     fnmatch.fnmatchcase(n.lower(), low[2]) for n in GUARD_STATE)))
        if state and rule_on("guard-herd-state"):
            name = "/".join((".herd",) + tuple(rest))
            return (rest[-1] if len(rest) == 3 else name,
                    f"Herd guard: `{name}` is Herd's own state, written only by the herd CLI: run "
                    + ("`herd done`." if rest and rest[-1] == "evidence.md" else "`herd verify` or `herd note`."))
    try:
        rel = full.relative_to(os.path.realpath(root)).as_posix()
    except ValueError:  # outside the project
        return None
    def match(g):
        try:
            return herd_triage.glob_match(rel, g) or herd_triage.glob_match(rel.lower(), g.lower())
        except (ValueError, re.error):  # a broken glob in herd.toml protects nothing and stops nothing
            return False
    template = any(match(t) for t in ENV_TEMPLATES)
    for g in globs:
        if match(g) and not (template and g in GUARD_PATHS) and rule_on("guard-protected-path"):
            return g.removeprefix("**/"), (f"Herd guard: `{rel}` is protected (`{g}`, a Herd default or `[guard] protected_paths`). "
                       "Ask the human one question and stop.")
    return None


def guard(root, hook):  # noqa: C901
    """PreToolUse hook on Bash and the edit tools. None allows; a dict is the deny output. Bash and edits are
    checked only while a task is active; with none, only edits and shell writes after /herd:run before `herd init`
    (init_first).
    Each denial during a task is a `guard` note.
    It reads command text, so bash -c, scripts and aliases pass (a Non-Goal)."""
    if not isinstance(hook, dict):
        return None
    slug = active_slug(root) if root else None
    if slug and (not _dir(root, slug).exists() or cancelled(root, slug)):
        slug = None
    tool, inp = hook.get("tool_name"), hook.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    if not slug:
        hit = init_first(hook)
        return _deny(root, None, tool, *hit) if hit else None
    cwd = str(hook.get("cwd") or root)
    globs, commands = guard_config(root)
    logs = hook.get("transcript_path")
    logs = os.path.realpath(os.path.dirname(logs)) if isinstance(logs, str) and logs else None
    hit = None

    plugin = os.environ.get("PLUGIN_ROOT") or os.environ.get("CLAUDE_PLUGIN_ROOT")
    plugin = os.path.realpath(plugin) if plugin else None
    project = os.path.realpath(root)
    if plugin and (project == plugin or project.startswith(plugin + os.sep) or plugin.startswith(project + os.sep)):
        plugin = None  # developing Herd with Herd: the plugin is the project

    def _session_log(path):  # the session logs (*.jsonl, subagents/), which the pre-init hook reads; memory/ stays free
        full = os.path.realpath(os.path.join(here if tool == "Bash" else cwd, os.path.expanduser(path)))
        if plugin and (full == plugin or full.startswith(plugin + os.sep)) and rule_on("guard-herd-plugin"):
            return "Herd plugin", ("Herd guard: the installed Herd plugin (its hooks and skills) is "
                                   "not edited during a task. Ask the human one question and stop.")
        return logs and full.startswith(logs + os.sep) and (full.endswith(".jsonl") or f"{os.sep}subagents{os.sep}" in full) and (
            rule_on("guard-session-log") and ("session log", "Herd guard: Claude Code's session logs are read by Herd and written only by "
            "Claude Code. Ask the human one question and stop."))
    here = cwd
    if tool in EDIT_TOOLS:
        path = inp.get("file_path") or inp.get("notebook_path")
        hit = ((_session_log(path) or _protected(root, cwd, path, globs) or _human_check_edit(root, slug, cwd, tool, path, inp))
               if isinstance(path, str) and path else None)
    elif tool == "apply_patch" and isinstance(inp.get("command"), str):
        hit = next((h for p in _patch_targets(inp["command"])
                    if (h := _session_log(p) or _protected(root, cwd, p, globs))), None)
    elif tool == "Bash" and isinstance(inp.get("command"), str):
        try:  # the shell parse is quadratic: a huge line would outlast the hook's timeout, which allows it
            segments = _segments(inp["command"]) if len(_shell_text(inp["command"])) <= GUARD_MAX_CHARS else None
        except RecursionError:
            segments = None
        if segments is None and rule_on("guard-command"):
            hit = "unreadable command", ("Herd guard: this command is too long or nested too deep for the guard to "
                                         "read during a task. Split it into shorter commands.")
        for words in segments or []:  # `here` follows `cd` and `pushd` along the chain
            if Path(words[0]).name in ("cd", "pushd") and len(words) > 1:
                here = os.path.normpath(os.path.join(here, os.path.expanduser(words[-1])))
                continue
            hooked = next((words[i + 1] for i, w in enumerate(words[:-1])  # herd.py guard, -m herd, -mscripts.herd
                           if words[i + 1] in HOOK_COMMANDS and "herd" in w.lower()), None)
            if hooked and rule_on("guard-hook-command"):
                hit = f"herd {hooked}", (f"Herd guard: `herd {hooked}` runs only as a Claude Code hook, with Claude "
                                         "Code's own input.")
                break
            unstage = UNSTAGE[0] & set(words) and not UNSTAGE[1] & set(words)
            dry = DRY_RUN & set(words[1:]) or (_git_sub(words) in ("clean", "push")  # -n is a dry run for both
                                               and any(SHORT.fullmatch(w) and "n" in w for w in words))
            rule = None if dry else next((r for r in commands if _rule_hit(r, words, here)
                                          and not (r == "git restore ." and unstage)), None)
            if rule and rule_on("guard-command"):
                hit = rule, (f"Herd guard: `{rule}` is not allowed during a task. "
                             + GUARD_WHY.get(rule, "It is irreversible: ask the human one question and stop."))
                break
            hit = next((h for p in _written(words, here) if (h := _session_log(p) or _protected(root, here, p, globs))), None)
            if hit:
                break
    return _deny(root, slug, tool, *hit) if hit else None


def _edited_text(tool, inp, current):
    """The file an edit tool would leave, or None when that cannot be told (the edit would fail anyway)."""
    if tool == "Write":
        return inp.get("content") if isinstance(inp.get("content"), str) else None
    edits = inp.get("edits") if tool == "MultiEdit" else [inp] if tool == "Edit" else None
    if not isinstance(edits, list):
        return None
    for e in edits:
        old, new = (e.get("old_string"), e.get("new_string")) if isinstance(e, dict) else (None, None)
        if not (isinstance(old, str) and isinstance(new, str) and old and old in current):
            return None
        current = current.replace(old, new) if e.get("replace_all") else current.replace(old, new, 1)
    return current


def _human_check_edit(root, slug, cwd, tool, path, inp):
    """(rule, reason) when an edit tool would change the check of a human criterion frozen at the first verify, which
    `herd done` refuses (human-check-changed) and only the human can settle: the edit is stopped before it is made.
    Allowed as `herd done` allows it: narrowing a shared human check, or after a `herd note --human-change` for that
    id that verify has not used yet. A shell write to task.toml is not read here; `herd done` still refuses it."""
    d = _dir(root, slug)
    if (os.path.realpath(os.path.join(cwd, os.path.expanduser(path))) != os.path.realpath(d / "task.toml")
            or not rule_on("guard-human-check")):
        return None
    frozen = _state(d / "frozen.json", None)
    try:
        new = tomllib.loads(_edited_text(tool, inp, (d / "task.toml").read_text()) or "")
    except (OSError, tomllib.TOMLDecodeError, TypeError):
        return None
    if not isinstance(frozen, dict) or not isinstance(new.get("criteria"), list):
        return None
    now = {c.get("id"): c for c in new["criteria"] if isinstance(c, dict)}
    try:  # a check this edit leaves as it was is not the edit's doing: restoring one of two changed checks is allowed
        crit = tomllib.loads((d / "task.toml").read_text()).get("criteria")
        before = {c.get("id"): c.get("check") for c in crit if isinstance(c, dict)} if isinstance(crit, list) else {}
    except (OSError, tomllib.TOMLDecodeError):
        before = {}
    shared = {cid for ids in shared_human_checks([dict(c, id=cid) for cid, c in frozen.items() if isinstance(c, dict)])
              for cid in ids}
    noted = {n["text"].split(":", 1)[0].strip(): n["at"] for n in load_notes(root, slug) if n.get("kind") == "human-change"}
    for cid, f in frozen.items():
        c = now.get(cid)
        if (not isinstance(f, dict) or f.get("source") != "human" or not isinstance(c, dict)
                or c.get("check") in (f.get("check"), before.get(cid, f.get("check")))
                or (cid in noted and f.get("by_note") != noted[cid])
                or (cid in shared and isinstance(c.get("check"), str)  # `herd done` asks for the whole check too
                    and (narrows(f["check"], c["check"]) or narrows_k(f["check"], c["check"])))):
            continue
        return "human check", (f"Herd guard: the check of human criterion {cid} is frozen since the first herd verify: "
                               f"`{f.get('check') or ''}`. Keep it; put another check in an agent-proposed "
                               "criterion. If the human changed it, log their words first with "
                               f"`herd note --human-change \"{cid}: <their words>\"`.")
    return None


def _herd_verbs(command):
    """The init, reopen and done commands a Bash line runs, in order: `herd.py` or `herd` as a word followed by the
    verb, in any simple command. Text inside a quoted argument (grep "herd done") is not a run."""
    if "herd" not in command:
        return []
    try:
        segments = _segments(command)
    except (ValueError, RecursionError):
        return []
    return [words[i + 1] for words in segments for i, w in enumerate(words[:-1])
            if Path(w).name in ("herd.py", "herd") and words[i + 1] in ("init", "reopen", "done")]


def init_first(hook):  # noqa: C901
    """(rule, reason) when an edit inside the project comes while no task is active, in a session whose latest
    /herd:run message has no successful `herd init` or `herd reopen` after it (the run skill's step 1 was skipped,
    so red first could never be proven), or whose last successful one of init, reopen and `herd done` is done (the
    evidence is final: a change needs `herd reopen`). None otherwise: a session that never ran /herd:run, an edit
    outside the project (a plan in the home folder), or while init or reopen is the latest.
    A Bash command counts as an edit when it writes into the project (_bash_writes: redirections, sed -i, tee, cp,
    mv and the rest, or inline python/node/ruby/perl code that writes files); read-only commands and herd's own pass.
    Subagent and meta lines are skipped. ponytail: a script file run by Bash that writes is not seen."""
    tool = hook.get("tool_name")
    if os.environ.get("HERD_HOST") == "codex" or (tool not in EDIT_TOOLS and tool != "Bash"):
        return None
    inp = hook.get("tool_input") if isinstance(hook.get("tool_input"), dict) else {}
    log = hook.get("transcript_path")
    path = inp.get("command") if tool == "Bash" else inp.get("file_path") or inp.get("notebook_path")
    if not (isinstance(path, str) and path and isinstance(log, str) and log):
        return None
    cwd = hook.get("cwd") if isinstance(hook.get("cwd"), str) and hook.get("cwd") else os.getcwd()
    base = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or cwd)

    def inside(full):
        return full == base or full.startswith(base.rstrip(os.sep) + os.sep)
    if tool == "Bash":
        if not any(inside(full) for full in _bash_writes(path, cwd)):
            return None
    elif not inside(os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))):
        return None
    asked, state, pending = False, None, {}  # state: "started" (init or reopen), "done", or None
    try:
        with open(log, "rb") as f:
            for raw in f:
                if b"herd" not in raw and not any(i in raw for i in pending):
                    continue
                try:
                    d = json.loads(raw)
                    if d.get("isSidechain"):
                        continue
                    content = d["message"]["content"]
                    content = [{"type": "text", "text": content}] if isinstance(content, str) else content
                    for c in content if isinstance(content, list) else []:
                        if not isinstance(c, dict):
                            continue
                        if (d["type"] == "user" and not d.get("isMeta") and c.get("type") == "text"
                                and isinstance(c.get("text"), str) and RUN_MESSAGE.match(c["text"])):
                            asked, state, pending = True, None, {}
                        elif (d["type"] == "assistant" and c.get("type") == "tool_use" and c.get("name") == "Bash"
                              and (verbs := _herd_verbs(str((c.get("input") or {}).get("command", ""))))):
                            pending[str(c.get("id")).encode()] = "done" if verbs[-1] == "done" else "started"
                        elif (d["type"] == "user" and c.get("type") == "tool_result" and not c.get("is_error")
                              and str(c.get("tool_use_id")).encode() in pending):
                            state = pending[str(c.get("tool_use_id")).encode()]
                except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                    continue
    except (OSError, ValueError):
        return None
    if not asked or state == "started":
        return None
    if state == "done":
        if not rule_on("guard-done-final"):
            return None
        return ("herd done final", "Herd guard: this /herd:run session's task passed `herd done`, so its evidence is "
            "final and an edit now would change the work after it was verified. To change it, run "
            "`herd reopen <slug>`, then `herd verify` and `herd done` again.")
    if not rule_on("guard-init-first"):
        return None
    return "herd init first", ("Herd guard: this session ran /herd:run and no `herd init` has run since, so no task is "
                               "active and red first cannot be proven. Shell commands that write into the project "
                               "(sed -i, cat >, tee, a python heredoc) count as edits too. Run `herd init <slug> \"<goal>\" --request "
                               "\"<the request, verbatim>\"` first (run skill step 1; `--quick` for the quick route), "
                               "or `herd reopen <slug>` to continue a task, then edit.")


INTERPRETERS = re.compile(r"(python[\d.]*|pypy3?|node|nodejs|ruby|perl|deno|bun)")
SCRIPT_WRITE = re.compile(r"""open\([^)]*,\s*(?:mode\s*=\s*)?['"][rbt]*[wax+]|\.write_(?:text|bytes)\(|"""
                          r"""\bfs\.(?:writeFile|appendFile|rename|unlink|copyFile)|writeFileSync|appendFileSync|"""
                          r"""\bshutil\.(?:copy|move)|\bos\.(?:rename|replace|remove|unlink)\b|File\.(?:write|open)""")
SCRIPT_PATH = re.compile(r"""(?:open|Path|writeFileSync|appendFileSync|File\.write)\(\s*r?['"]([^'"]+)['"]""")


def _bash_writes(command, cwd):
    """Real paths a Bash command writes (for init_first): the targets _written finds in each simple command, with `cd`
    and `pushd` followed and sed's own script left out; `git apply` and `patch` (not --check or --dry-run) write the
    folder they run in; inline interpreter code (`python3 - <<EOF`, `-c`, `-e`) that writes files writes the paths
    it names in open(...) or Path(...), else the folder it runs in. A herd command writes only through redirections.
    `$VAR` is expanded from the environment; a path or `cd` that still holds one is unknown, and relative writes
    after an unknown `cd` are not counted (0.23.2: `cd "$TMPDIR" && printf x > m.py` was denied)."""
    out, here = [], cwd
    for words in _segments(command):
        name = Path(words[0]).name
        if name in ("cd", "pushd") and len(words) > 1:  # `cd "$TMPDIR"`: expanded from the environment, else unknown
            target = os.path.expandvars(os.path.expanduser(words[-1]))
            here = None if "$" in target else os.path.normpath(os.path.join(here or "/", target)) if (
                here or os.path.isabs(target)) else None
            continue
        paths = _written(words, here)
        if name == "sed" and not any(w in ("-e", "-f") or w.startswith(("--expression", "--file")) for w in words):
            script = next((w for w in words[1:] if not w.startswith("-")), None)
            paths = [p for p in paths if p != script]
        if (name == "patch" or words[:2] == ["git", "apply"]) and not {"--check", "--dry-run", "--stat"} & set(words):
            paths.append(".")
        elif INTERPRETERS.fullmatch(name) and (len(words) == 1 or {"-", "-c", "-e", "<<", "<<<"} & set(words)
                                               or any(SHORT.fullmatch(w) and "i" in w for w in words[1:])):
            if name == "perl" and any(SHORT.fullmatch(w) and "i" in w for w in words[1:]):
                paths.append(".")
            elif SCRIPT_WRITE.search(code := command.replace('\\"', '"').replace("\\'", "'")):
                paths += SCRIPT_PATH.findall(code) or ["."]
        paths = [os.path.expandvars(os.path.expanduser(p)) for p in paths]  # a variable left unset is not a path
        out += [os.path.realpath(os.path.join(here or "", p)) for p in paths
                if "$" not in p and (here or os.path.isabs(p))]
    return out


def _deny(root, slug, tool, rule, reason):
    """The deny output, noted on the active task when there is one."""
    try:
        if slug:
            add_note(root, slug, "guard", f"{tool}: {rule}")
    except Exception as e:  # noqa: BLE001 - a log that cannot be written never turns a denial into an allow
        print(f"herd guard: denied, but the guard note could not be written: {e!r}"[:300], file=sys.stderr)
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def guard_line(notes):
    """`Guard: N denied (git push x2, .env x1)`; None when there are no guard notes."""
    rules = [str(n.get("text") or "?").split(": ", 1)[-1] for n in notes if n.get("kind") == "guard"]
    denied = [f"{r} x{rules.count(r)}" for r in dict.fromkeys(rules)]
    return f"Guard: {len(rules)} denied ({', '.join(denied)})" if rules else None


# ---- problems -------------------------------------------------------------

def missing_programs(ev):
    """The attacks whose latest note lacks its program run (n/a needs none): --example with --expect on the
    standard route at every risk, --refuses at medium and high risk."""
    if ev.get("route") in LIGHT_ROUTES:
        return []
    latest = {a["attack"]: a for a in ev.get("attacks") or []}
    def proof(a):
        return f"--covered-by {a['covered_by']}" if a.get("covered_by") else '--check "<tests>"'

    out = []
    for name, flag, what in REQUIRED_PROGRAMS:
        a = latest.get(name)
        if a is None or a["status"] == "na" or not (flag == "example" or full_rules(ev)):
            continue
        lacks = flag if not a.get(flag) else "expect" if flag == "example" and not a.get("expect") else None
        owned = flag == "example" and bool(ev.get("owned")) and full_rules(ev)  # D5: cases stand for the text
        if owned and a.get("example"):
            lacks = None if a.get("cases") else "cases"
        if lacks:
            flags = f'--{flag} "<cmd>"' + (' --cases "<folder>"' if owned else
                                           ' --expect "<text>"' if flag == "example" else "")
            na = ("" if flag != "refuses" or name == "collision" else  # collision: its `what` names --refuses "n/a: ..."
                  f'; if no such input can exist, log the whole attack as n/a instead: `herd note --tried --attack '
                  f'{name} "n/a: <reason>"`')
            out.append(f"{name} has no --{lacks}: log it again with `herd note --tried --attack {name} {proof(a)} "
                       f'{flags} "what it shows"` ({what}), then run `herd verify`{na}')
    return out


def attack_problems(root, slug, ev):
    """The standard-route attack rules: each attack passing or n/a, and each program run its route requires."""
    out = []
    best = _attack_states(ev.get("attacks"))
    why = {"failing": "its command fails", "zero": "its command ran zero tests", "nocheck": "logged without a command",
           "vacuous": "its command runs no project code"}
    missing = [a for a in ATTACKS if best.get(a, ("none",))[0] not in ("passing", "na")]
    latest = {a["attack"]: a for a in ev.get("attacks") or []}
    fault = {a: latest[a]["owned_fault"] for a in missing if (latest.get(a) or {}).get("owned_fault")}  # issue #443
    if missing and rule_on("attack-incomplete"):
        out.append("adversarial pass incomplete (skills/run/adversarial.md): "
                   + "; ".join(f"{a} ({fault[a]})" if a in fault else
                               f"{a} ({why.get(best.get(a, ('none',))[0], 'no passing command')}): {ATTACKS[a]}"
                               for a in missing)
                   + ". Log each with `herd note --tried --attack <name> --check \"<command>\" \"what it shows\"`,"
                   " then run `herd verify`")
    out += [p for p in missing_programs(ev) if p.split(" ", 1)[0] not in fault] if rule_on("program-missing") else []
    return out


def added_test_files(root, start):
    """The task's added or changed Python test files, by name structure (TEST_FILE, not conftest.py, not under a
    fixtures or testdata folder), from the git diff since `herd init`. [] when git cannot tell (no commit at init)."""
    if not start.get("head"):  # no commit at init: git cannot tell what the task added
        return []
    mine = task_changes(root, start, changed_since(root, start["head"])) or []
    return [f for f in sorted(mine) if f.endswith(".py") and TEST_FILE.match(Path(f).name) and Path(f).name != "conftest.py"
            and not {"fixtures", "testdata"} & set(Path(f).parts[:-1])]


# loads the file by its path: `python3 -m unittest <path>` would read a dotted name (test_a.test.py) as a module path;
# -B writes no __pycache__, which would change the workspace after the verify and make the evidence stale
NO_FRAMEWORK = 75  # RUN_ONE_TEST_FILE exit: the file imports pytest and pytest is not installed (issue #330)
RUN_ONE_TEST_FILE = ("import importlib.util as u, sys, unittest\n"
                     "try:\n    import tests  # a project's test package, when it has one (this repo: plugin/ on the path)\n"
                     "except ImportError:\n    pass\n"
                     "spec = u.spec_from_file_location('added_test', sys.argv[1])\n"
                     "mod = u.module_from_spec(spec)\n"
                     "try:\n    spec.loader.exec_module(mod)\n"
                     f"except ModuleNotFoundError as e:\n    if e.name == 'pytest':\n        sys.exit({NO_FRAMEWORK})\n    raise\n"
                     "suite = unittest.TestLoader().loadTestsFromModule(mod)\n"
                     "result = unittest.TextTestRunner().run(suite)\n"
                     "sys.exit(1 if result.failures or result.errors else 0)\n")


PYTEST_PASSED = (0, 5)  # pytest exit codes: all tests passed, or no tests were collected
PYTEST_NOT_RUN = (3, 4)  # pytest internal or usage error: the tests did not run, so a warning, not a refusal


def _added_test_command(root):
    """(command, problem): herd.toml `[test] command`, else the python test command of herd detect, else None. problem
    is one `herd.toml:` line when [test] is set wrongly."""
    path = Path(root) / "herd.toml"
    try:
        cfg = tomllib.loads(path.read_text() if path.exists() else "").get("test")
    except (OSError, tomllib.TOMLDecodeError) as e:
        return None, f"herd.toml: cannot be read ({' '.join(str(e).split())}): fix it, then run `herd done` again"
    if cfg is None:
        return next((d["test"] for d in herd_detect.detect(root) if d["type"] == "python"), None), None
    cmd = cfg.get("command") if isinstance(cfg, dict) else None
    if not isinstance(cmd, str) or not cmd.strip():
        return None, 'herd.toml: [test] needs command = "<test command>", a string that is not blank'
    return cmd, None


def _shell(root, cmd, timeout):
    """Exit code of cmd run by the shell in root. Its output is discarded, never read. Raises TimeoutExpired."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")  # no __pycache__ in the workspace after the verify
    return subprocess.run(cmd, shell=True, cwd=root, env=env, timeout=timeout, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


def _runner_starts(root, cmd):
    """Whether `<cmd> --version` exits 0. A runner that cannot start (missing, or its framework not importable) does not."""
    try:
        return _shell(root, f"{cmd} --version", ADDED_TEST_TIMEOUT) == 0
    except subprocess.TimeoutExpired:
        return False


def _warn(f, shown, why):
    """A warning on stderr: the added file was not run. shown is the command line that was not run."""
    print(f"warning: added test file {f} not run: `{shown}` {why}. Install the runner or its framework, or set "
          "[test] command in herd.toml, then run `herd done` again", file=sys.stderr)


def _pytest_one(root, cmd, f):
    """The problem line for the added pytest file f, or None: it passed, or it was warned on stderr."""
    shown = f"{cmd} {shlex.quote(f)}"
    try:
        code = _shell(root, shown, ADDED_TEST_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"added test file {f} fails (`{shown}` timed out after {ADDED_TEST_TIMEOUT} s): fix it, then run `herd verify`"
    if code in PYTEST_PASSED:
        return None
    if not _runner_starts(root, cmd):
        _warn(f, shown, "cannot start")
    elif code in PYTEST_NOT_RUN:
        _warn(f, shown, f"exited {code}: pytest did not run the tests")
    else:
        return f"added test file {f} fails (`{shown}` exited {code}): fix the test or the code, then run `herd verify`"
    return None


def project_python(root):
    """The Python an added unittest-style file runs with: the project's virtual environment (.venv or venv), else the
    `python3` on PATH, which the task's checks also run, else Herd's own. Herd's own Python may lack the project's
    packages (0.24.12 eval, sympy-13551: no mpmath, so a correct task was refused)."""
    for env in (".venv", "venv"):
        exe = Path(root) / env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if exe.is_file() and os.access(exe, os.X_OK):
            return str(exe)
    return shutil.which("python3") or shutil.which("python") or sys.executable


def _unittest_one(root, f):
    """The problem line for the added unittest-style file f, or None: it passed, or it was warned on stderr."""
    python = project_python(root)
    try:
        p = subprocess.run([python, "-B", "-c", RUN_ONE_TEST_FILE, f], cwd=root, capture_output=True, text=True,
                           errors="replace", timeout=ADDED_TEST_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"added test file {f} fails (timed out after {ADDED_TEST_TIMEOUT} s): fix it, then run `herd verify`"
    if p.returncode == 0:
        return None
    if p.returncode == NO_FRAMEWORK:
        _warn(f, f"{python} -m unittest {shlex.quote(f)}", "cannot import pytest, which the file needs")
        return None
    lines = [x for x in (p.stdout + p.stderr).splitlines() if x.strip()]
    why = next((x for x in lines if x.startswith(("FAIL:", "ERROR:"))), lines[-1] if lines else "no output")
    return f"added test file {f} fails ({why}): fix the test or the code, then run `herd verify`"


def _at_start(root, start, f):
    """Whether test file f existed at the task's start commit."""
    head = start.get("head")
    return bool(head) and not subprocess.run(["git", "cat-file", "-e", f"{head}:./{f}"], cwd=root,
                                             capture_output=True).returncode


def suite_ran_file(f, tests):
    """Whether a regression run's test ids (unittest `pkg.test_x.T.test_a`, JUnit `pkg.test_x.T::test_a`) hold a
    test of file f."""
    mod = str(Path(f).with_suffix("")).replace(os.sep, ".").replace("/", ".")
    return any(t == mod or t.startswith((mod + ".", mod + "::")) for t in tests or {})


def added_tests_failing(root, start, defer=None):
    """`herd done` runs the task's added or changed test files, one process each, and returns one problem line per
    file that has a failing test, naming it (rule added-tests-failing). Only those files run, never the suite.
    In a repository whose test command is pytest (herd.toml `[test] command`, else herd detect) they run with that
    command. A runner that cannot start is a warning on stderr, not a refusal (issue #330)."""
    files = added_test_files(root, start)
    if not files:
        return []
    cmd, problem = _added_test_command(root)
    if problem:
        return [problem]
    pytest = cmd is not None and any(Path(w).name == "pytest" for w in _command_words(cmd))
    out = []
    for f in files:
        line = _pytest_one(root, cmd, f) if pytest else _unittest_one(root, f)
        if line and defer is not None and _at_start(root, start, f):
            defer.append((f, line))  # an existing file: the regression suite compares it with the start commit
        elif line:
            out.append(line)
    return out


# a line that checks or defines a test, in the common frameworks (unittest, pytest, Jest and Mocha, Go, RSpec, JUnit)
TEST_LINE = re.compile(r"\bassert|\bexpect\b|\braises\b|\bdef test|\bfunc Test|(?<![\w.])(?:it|test|describe)\s*\("
                       r"|\.should\b|\bt\.(?:Error|Fatal)|@Test\b|\bfail\(", re.I)
# a line that turns a test off
SKIP_LINE = re.compile(r"@(?:unittest\.)?skip|\bskipTest\(|pytest\.mark\.(?:skip|xfail)|pytest\.(?:skip|xfail)\(|"
                       r"\b(?:it|test|describe)\.(?:skip|todo)\(|\bx(?:it|test|describe)\s*\(|\bt\.Skip|@Disabled|@Ignore",
                       re.I)


def _test_path(path):
    """A test file by name or folder (TEST_FILE, TEST_DIRS), not test data (fixtures, testdata)."""
    parts = Path(path).parts
    low = {x.lower() for x in parts[:-1]}
    return bool(parts) and not {"fixtures", "testdata"} & low and (bool(TEST_DIRS & low) or bool(TEST_FILE.match(parts[-1])))


def _new_tests(root, head, mine):
    """Issue #420: the test files the task created before its red run, as they were then ({path: text}). The
    designer writes them; `herd done` compares the builder's later edits with this copy."""
    out = {}
    for f in mine:
        if not _test_path(f) or (head and not subprocess.run(["git", "cat-file", "-e", f"{head}:./{f}"], cwd=root,
                                                             capture_output=True).returncode):
            continue  # not a test file, or it existed at init: weakened_tests reads git for those
        try:
            data = (Path(root) / f).read_bytes()
        except OSError:
            continue
        if len(data) <= RED_TEST_MAX and b"\0" not in data[:8000]:
            out[f] = data.decode(errors="replace")
    return out


def _code_lines(path, lines):
    """Counter of the stripped lines of a test file, without the lines inside a string that spans several lines: in
    a Python file that is data (a test that writes a test file, such as pytest's `makepyfile` with a triple-quoted text), so an
    `xfail` or `skip` there turns no test off (0.24.12 eval: pytest-7490). A file that does not tokenize keeps all."""
    inside = set()
    if str(path).endswith(".py"):
        try:
            for tok in tokenize.generate_tokens(iter([x + "\n" for x in lines]).__next__):
                if tok.type == tokenize.STRING and tok.end[0] > tok.start[0]:
                    inside.update(range(tok.start[0], tok.end[0] - 1))  # the lines after the opening one: 1-based
        except (tokenize.TokenError, SyntaxError, IndentationError):
            inside = set()
    return Counter(x.strip() for i, x in enumerate(lines) if i not in inside)


def _strings_out(path, lines):
    """The lines of a Python file with the text inside its plain strings blanked: `["@unittest.skip"]` holds no skip
    (0.24.19 eval, pytest-10081). An f-string can hold code, so it stays. Another file, or one that does not tokenize,
    is returned as it is."""
    if not str(path).endswith(".py"):
        return lines
    out = [x + "\n" for x in lines]
    try:
        toks = [t for t in tokenize.generate_tokens(iter(out).__next__) if t.type == tokenize.STRING]
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return lines
    for t in reversed(toks):
        if "f" in re.match(r"\w*", t.string)[0].lower():
            continue
        (r1, c1), (r2, c2) = t.start, t.end
        for r in range(r1, r2 + 1):
            a, b = c1 if r == r1 else 0, c2 if r == r2 else len(out[r - 1]) - 1
            out[r - 1] = out[r - 1][:a] + " " * (b - a) + out[r - 1][b:]
    return [x[:-1] for x in out]


def skip_lines(path, lines):
    """Counter of the stripped lines of a test file that turn a test off (SKIP_LINE), text in strings left out."""
    return Counter(x.strip() for x, code in zip(lines, _strings_out(path, lines)) if SKIP_LINE.search(code))


def _original(root, start, f, red_tests=None):
    """The text test file f had at `herd init`, else before the red run (red_tests), else None (new since, binary)."""
    p = subprocess.run(["git", "show", f"{start.get('head')}:./{f}"], cwd=root, capture_output=True)
    if p.returncode:
        text = (red_tests or {}).get(f)
        return text if isinstance(text, str) else None
    return None if b"\0" in p.stdout[:8000] else p.stdout.decode(errors="replace")


def weakened_tests(root, start, red_tests=None):
    """{path: (checks removed or changed, skips added)} for the test files that existed at `herd init` (or that the
    task wrote before its red run, red_tests: issue #420) and that the task changed so that a line checking or
    defining a test (TEST_LINE) is gone or changed, or a skip (SKIP_LINE) is added; a deleted test file loses all its
    checks. A line moved or re-indented is not a change; added tests are not either. {} when git cannot tell (no
    commit at init)."""
    head = start.get("head")
    if not head:
        return {}
    mine = task_changes(root, start, _since(root, head, git_state(root))) or []
    red_tests = red_tests or {}
    out = {}
    for f in sorted(set(mine) | set(red_tests)):
        if not _test_path(f):
            continue
        text = _original(root, start, f, red_tests)
        if text is None:
            continue
        old = text.splitlines()
        try:
            new = (Path(root) / f).read_text(errors="replace").splitlines()
        except OSError:
            new = []  # deleted
        gone, kept = _code_lines(f, old), _code_lines(f, new)
        removed = sum(n - kept[x] for x, n in gone.items() if n > kept[x] and TEST_LINE.search(x))
        skips = sum((skip_lines(f, new) - skip_lines(f, old)).values())
        if removed or skips:
            out[f] = (removed, skips)
    return out


def _request_text(root, slug):
    path = Path(_dir(root, slug)) / "request.md"
    try:
        return path.read_text(errors="replace") if path.exists() else None
    except OSError:
        return None


def weakened_lines(root, slug, start, notes):
    """`herd done` refuses an existing test file whose checks the task removed, changed or skipped, unless a
    `test-change` note explains each changed test and quotes the request for it (rule existing-tests-changed). Existing tests guard behaviour
    the request did not ask to change: a run that rewrites them to fit its own change hides a regression. A test
    the task wrote itself before red may also be corrected when it, not the code, was wrong (herd_redtests)."""
    red_tests = _state(Path(_dir(root, slug)) / "red-tests.json", {})
    weak = weakened_tests(root, start, red_tests if isinstance(red_tests, dict) else {})
    request = _request_text(root, slug) if weak else None
    changes = [n for n in notes if n.get("kind") == "test-change"]
    out = []
    for f, (removed, skips) in sorted(weak.items()):
        fault = herd_redtests.unexplained(sys.modules[__name__], f, _original(root, start, f, red_tests),
                                          herd_redtests.current(root, f), changes, request)
        if not fault:
            continue
        what = ", ".join(x for x in (f"{removed} check line{'s' * (removed != 1)} removed or changed" if removed else "",
                                     f"{skips} skip{'s' * (skips != 1)} added" if skips else "") if x)
        if isinstance(red_tests, dict) and isinstance(red_tests.get(f), str) and not _at_start(root, start, f):
            how = herd_redtests.judged(sys.modules[__name__], root, slug, f, red_tests[f])
            if how is None:
                continue
            out.append(f"test file {f} was weakened since the red run ({what}): the task wrote it before red, and a "
                       "test is not changed to fit the code. " + (how or "Restore it and fix the code instead; if the "
                       f"request asks for this change, {fault}"))
            continue
        since = "the red run" if f in red_tests else "`herd init`"
        out.append(f"existing test file {f} was weakened since {since} ({what}): existing tests guard behaviour "
                   "the request did not ask to change, and one that contradicts your change may mean you fixed the wrong "
                   f"place. Restore them and fix the code instead; if the request asks for this change, {fault}")
    return out


def done_problems(root, slug, check_regression=True, regression_timeout=None, regression_result=None):
    """Every refusal of `herd done`, including a fresh regression check; Herd state is not written here.
    `herd done` and `herd supervise` both decide with it, so they cannot disagree (issue #382). Unreadable state is
    a problem, never a crash. With a regression suite, a changed test file that existed at the start and fails is
    judged by the suite, which compares each test with the start commit: a test that failed there too (no network in
    the sandbox, 0.24.12 eval requests-5414) does not refuse. The suite must have run that file."""
    c = cancelled(root, slug)
    if c:  # issues #417 and #431: green evidence does not complete a cancelled task
        return [f"task {slug} was cancelled at {c.get('at')}: a cancelled task cannot be done; start a new one with "
                "`herd init`"]
    defer = [] if check_regression and suite_guards(root, slug) else None
    try:
        probs = problems(root, slug, defer=defer)
    except STATE_ERRORS as e:
        return [f"task {slug} state cannot be read: {' '.join(str(e).split())[:300]}"]
    if (not probs and (pr_wanted(root) or (_dir(root, slug) / "pr").exists()) and rule_on("done-uncommitted")
            and _git(root, "status", "--porcelain", "--", *OWN_FILES).strip()):
        probs = ["commit the work first: pull requests are on, and the pull request must hold exactly the verified "
                 "code (commit, then `herd done`)"]
    if not probs and check_regression and rule_on("regression"):
        record = regression_baseline(root, slug)
        if record and record.get("status") == "unavailable":  # never a dead end: take it again from the start commit
            record = _rebuild_baseline(root, slug, record, regression_timeout)
        probs, result = _suite_problems(root, slug, record, regression_timeout)
        if regression_result is not None:
            regression_result.update(result)
        if not probs and record and record.get("status") in ("recorded", "lazy"):
            # The suite itself may generate tracked files: never accept stale criterion evidence. The added test
            # files already ran in the suite, so they are not run a third time.
            git_state(root, fresh=True)
            probs = problems(root, slug, added_tests=False)
        if not probs and defer:
            tests = (result.get("tests") or {}) if isinstance(result, dict) else {}
            probs = [line for f, line in defer if not suite_ran_file(f, tests)]
    return probs


def _suite_problems(root, slug, record, timeout):
    """The regression check of `herd done`: (refusals, the result regression.json keeps)."""
    files = herd_regression.fingerprint(root) if record and record.get("status") in ("recorded", "lazy") else None
    earlier = _reusable_suite_run(root, slug, record, files)
    if earlier:  # the same files already passed the suite: a commit of them does not run it again
        return [], dict(earlier, reused_from=earlier.get("at"))
    if record and record.get("status") == "lazy":  # the suite once, the start commit only for what fails now
        probs, result = herd_regression.check_lazy(root, record, timeout)
        moved = herd_regression.only_in_this_folder(root, record, probs, timeout)
        if moved:
            probs = [p for p in probs if p not in {f"existing test regressed: {k} (failed)" for k in moved}]
            base = result.get("baseline") or {}
            result = dict(result, baseline=dict(base, how=(
                f"{base.get('how')}; not counted, as they fail only in this folder and pass in a temporary checkout "
                f"of the finished code: {', '.join(moved[:5])}" + (f" and {len(moved) - 5} more" if len(moved) > 5 else ""))))
    else:
        probs, result = herd_regression.compare(root, record, timeout)
    if files and not probs and result.get("status") == "recorded":
        result = dict(result, files=files, start=_suite_key(record), at=now())
    return probs, result


def _suite_key(record):
    """What a suite run's verdict depends on besides the files: the frozen command and the start it is compared to."""
    return hashlib.sha256(json.dumps([record.get("spec"), record.get("commit"), record.get("tests")],
                                     sort_keys=True).encode()).hexdigest()


def _reusable_suite_run(root, slug, record, files):
    """The task's last passing suite run (regression.json) when it ran on exactly these files against the same
    baseline, else None: `herd done` after committing verified work then skips a second full run."""
    if not files:
        return None
    last = _state(Path(_dir(root, slug)) / "regression.json", {}) or {}
    if (isinstance(last, dict) and last.get("status") == "recorded" and last.get("files") == files
            and last.get("start") == _suite_key(record)):
        return last
    return None


def status_line(root, slug, record):
    """What `herd status` says when no rule refuses (issue #418): `done:` only once `herd done` passed and the task
    is no longer active, else `verified:` with what `herd done` still does. Status never runs the suite."""
    if (_dir(root, slug) / "evidence.md").exists() and active_slug(root) != slug:
        return "done: herd done passed and the evidence is still fresh and passing"
    suite = (" (it also runs the regression suite)" if record and record.get("status") in ("recorded", "lazy") else "")
    return f"verified: the criteria evidence is fresh and passing; not done yet: run herd done{suite}"


def _rebuild_baseline(root, slug, record, timeout):
    """The init baseline was unavailable (a suite over the init budget, a timeout on a loaded machine, or a task that
    0.24.6 sent to a background run): run it on the start commit now (herd_regression.rebuild), and keep it in start.json when it is recorded,
    so later `herd done` calls compare with it. Else the old record, with why."""
    path = _dir(root, slug) / "start.json"
    start = _state(path, {})
    new = herd_regression.rebuild(root, record, record.get("commit") or record.get("background") or start.get("head"),
                                  timeout)
    if new is None:
        return record
    if new.get("status") == "recorded":
        path.write_text(json.dumps(dict(start, regression=new)) + "\n")
        return new
    return dict(record, reason=f"{record.get('reason')}; again on the start commit at herd done: {new.get('reason')}")


def regression_baseline(root, slug):
    return _state(_dir(root, slug) / "start.json", {}).get("regression")


def problems(root, slug, added_tests=True, defer=None):
    """Reasons the task is not done, from stored evidence. Empty list means done. The added test files run last, and
    only when nothing cheaper refuses (added_tests False: not at all, after a suite run that covered them)."""
    with contextlib.nullcontext() if _once is not None else git_state_once():  # one git status for every rule
        return _problems(root, slug, added_tests, defer)


def _problems(root, slug, added_tests, defer=None):  # noqa: C901
    ev = load_evidence(root, slug)
    if ev is None:
        return ["no evidence yet: run `herd verify`"] if rule_on("no-evidence") else []
    if _stale(root, slug, ev) and rule_on("stale-evidence"):
        return ["evidence is stale (the workspace or task.toml changed after the last verify): run `herd verify`"]
    failing = [f"{r['id']} is failing: {r['text']}" for r in ev["results"] if r["status"] == "failing"]
    out = failing if rule_on("criterion-failing") else []
    out += herd_review.problems(sys.modules[__name__], root, slug, ev)
    if ev.get("changed_by_checks") and rule_on("checks-changed-work"):
        moved = ev["changed_by_checks"]
        out.append(f"the checks changed {', '.join(moved[:5])}{' and more' if len(moved) > 5 else ''} while they ran, "
                   "so the evidence does not describe the delivered files: make every check leave the work as it "
                   "found it (write scratch output to new files), then run `herd verify`")
    empty = [r["id"] for r in ev["results"] if r["status"] == "passing" and r.get("zero_tests")]
    if rule_on("zero-tests"):  # issue #410: an empty or all-skipped run proves nothing
        out += [f"{cid} ran zero tests (or skipped every test it found), so it proves nothing: make its check run "
                "the tests that show it" for cid in empty]
    if rule_on("passes-without-change"):
        out += counter_lines(root, slug, ev)
    if rule_on("flaky-check"):
        out += [f"{cid} passed and failed on the same work (flaky): find the cause, fix it, and log it with "
                f"`herd note --fixed \"{cid}: <the cause>\"`" for cid in flaky_open(ev, load_notes(root, slug))]
    if rule_on("fixed-check-failing"):
        out += [f"the check of fixed note \"{_clip(x['text'], 60)}\" fails (exit {x['exit_code']}): the bug it fixed is "
                "back; fix the code, then `herd verify`" for x in ev.get("fixed_checks") or [] if x["status"] != "passing"]
    if rule_on("declared-check-failing"):
        out += [f"the declared {x['name']} `{x['check']}` fails (exit {x['exit_code']}): fix it, then "
                "`herd verify`" for x in ev.get("declared") or [] if x.get("status") != "passing"]
    if (not failing and not empty and not any(r["status"] == "passing" for r in ev["results"])
            and rule_on("none-proven")):
        out.append("no criterion is proven: none has a check that ran and passed; give the criteria runnable checks")
    notes = load_notes(root, slug)
    start = _state(Path(_dir(root, slug)) / "start.json", {})  # Path: tests mock _dir with a str
    if rule_on("existing-tests-changed"):
        out += weakened_lines(root, slug, start, notes)
    code = _early_code(ev)
    if ev.get("red_unreadable") and rule_on("red-files-lost"):
        lost = ev["red_unreadable"] if isinstance(ev["red_unreadable"], list) else ["red.json or frozen.json"]
        out.append(f"{', '.join(lost)} in {_dir(root, slug)} is missing or unreadable, so red first and the criteria "
                   "freeze are lost: restore it, or cancel and start a new task")
    moved = [f for f, sha in (ev.get("state_files") or {}).items() if _file_sha(_dir(root, slug), f) != sha]
    if moved and not ev.get("red_unreadable") and rule_on("red-files-lost"):
        out.append(f"{', '.join(moved)} in {_dir(root, slug)} changed or went missing after the last verify, so red "
                   "first and the criteria freeze cannot be trusted: restore it, or cancel and start a new task")
    stashed = (ev.get("red") or {}).get("stashed")
    if (code or stashed or ev.get("legacy")) and not any(n["kind"] == "late-red" for n in notes) and rule_on("red-not-proven"):
        what = (f"{', '.join(code[:5])} changed before the first verify" if code
                else "a git stash was made on this branch between `herd init` and the first verify" if stashed
                else "start.json is missing (the task started before Herd 0.4.0, or the file was deleted), "
                     "so it cannot be checked")
        out.append(f"red first not proven: {what}. If that was deliberate, say why with "
                   "`herd note --late-red \"<why>\"`; it shows in the report and the PR")
    out += [f"human criterion {cid} {'was removed' if how == 'removed' else 'changed'} after the first verify: "
            "restore it exactly as the human wrote it; if the human changed it, record their words with "
            f"`herd note --human-change \"{cid}: <the human's words, quoting the new text>\"`"
            for cid, how in ev.get("human_changed") or []] if rule_on("human-criterion-changed") else []
    frozen_now = (_state(Path(_dir(root, slug)) / "frozen.json", {}) or {}) if ev.get("human_checks_changed") else {}
    split = {cid for ids in shared_human_checks([dict(c, id=i) for i, c in frozen_now.items() if isinstance(c, dict)])
             for cid in ids}
    out += [f"the check of human criterion {cid} changed after the first verify: restore it to "
            f"`{(frozen_now.get(cid) or {}).get('check', '')}`, or, if the human "
            f"changed it, record their words with `herd note --human-change \"{cid}: <the criterion text>\"`"
            + (". It shared that check with another human criterion, so it may also run a part of it (a test under the "
               "same target), while an agent-proposed criterion runs the whole check" if cid in split else "")
            for cid in ev.get("human_checks_changed") or []] if rule_on("human-check-changed") else []
    out += [f"human criterion {cid} is not a verbatim quote of the request: copy the human's words into its `text` "
            "and put your own scenario in an agent-proposed criterion; if the human reworded it or wrote it elsewhere "
            f"(a file they named), record their words with `herd note --human-change \"{cid}: <their words>\"`"
            for cid in ev.get("human_not_verbatim") or []] if rule_on("human-not-verbatim") else []  # None: no request
    out += [_uncovered_line(item) for item in ev.get("request_uncovered") or []] if rule_on("request-criterion-missing") else []
    out += [_spec_line(x) for x in ev.get("spec_uncovered") or []] if rule_on("request-spec-missing") else []
    out += [_spec_shared_line(x) for x in ev.get("spec_shared") or []] if rule_on("request-spec-shared") else []
    if (ev.get("human_not_verbatim") is not None and ev.get("route") not in LIGHT_ROUTES  # a request is recorded
            and not any(r.get("source") == "human" for r in ev["results"])
            and not any(n["kind"] == "human-change" for n in notes) and rule_on("human-criterion-none")):  # the human spoke
        out.append(NO_HUMAN)
    out += [_shared_line(ids) for ids in shared_human_checks(ev["results"])] if rule_on("human-check-shared") else []
    out += [f"open #{i} says {cid} is not fully met, and {cid} is a human criterion: meet it and close the note "
            f"(`herd note --fixed --closes {i} \"<what changed>\"`), or stop and report the task not done"
            for i, cid in limited_human(root, slug, ev, notes)] if rule_on("open-limits-human") else []
    if ev.get("route") == "quick" and rule_on("quick-red-unproven") and not any(n["kind"] == "late-red" for n in notes):
        out += _quick_red_lines(ev)
    if ev.get("route") not in LIGHT_ROUTES:
        out += attack_problems(root, slug, ev)
        out += design_problems(root, slug)
    if ev.get("route") == "fix":
        out += _fix_problems(root, slug, ev)
    if ev.get("route") == "docs" and ev.get("not_docs") and rule_on("docs-not-prose"):
        out.append(_docs_line(slug, ev["not_docs"]))
    if ev.get("route") == "docs" and (ev.get("red") or {}).get("failed") == 0 and rule_on("docs-red-failed"):
        out.append("docs route: no check failed at the first verify, so the checks do not show the docs changed: "
                   "write a check that fails before the edit (a grep for the new text)")
    if added_tests and not out and rule_on("added-tests-failing"):  # the slowest rule: it runs test files
        out += added_tests_failing(root, start, defer)
    return out


def _quick_red_lines(ev):
    """Issue #411: a quick task finishes only on checks seen failing at its first verify, unchanged since. Red
    records from before Herd 0.24.2 hold no ids: then only a red run where nothing failed is refused."""
    red, way = ev.get("red"), ("; if the request was already met or the check had to change, say why with "
                               "`herd note --late-red \"<why>\"`")
    if not red:
        return []
    ids = red.get("failing_ids")
    if ids is None:
        return ["red first not met: no check failed at the first verify" + way] if red.get("total") and not red.get(
            "failed") else []
    changed = set(ev.get("checks_changed") or [])
    return [f"red first not met: {r['id']} " + ("changed its check after the first verify, so the check that passes "
            "was never seen failing" if r["id"] in changed else "did not fail at the first verify") + way
            for r in ev["results"] if r["status"] == "passing" and (r["id"] not in ids or r["id"] in changed)]


def suite_guards(root, slug):
    """Whether `herd done` runs a regression suite for this task (a recorded or lazy baseline), which guards the
    existing behaviour of the whole project, so a fix task needs no passing check of its own at the first verify."""
    record = regression_baseline(root, slug)
    return bool(rule_on("regression") and isinstance(record, dict) and record.get("status") in ("recorded", "lazy"))


BROKEN_CHECK = (  # output that shows a check never reached the code it tests (rule red-broken-check)
    (re.compile(r"Operation not permitted"), "the sandbox or the system refused it (Operation not permitted)"),
    (re.compile(r"mktemp: .*failed"), "mktemp failed; write `mktemp -d \"${TMPDIR:-/tmp}/herd.XXXXXX\"`"),
    (re.compile(r"ImportError: cannot import name '\w+' from '[\w.]+' \(unknown location\)"),
     "the import found only a folder, not the module (ImportError ... unknown location): run from another folder?"),
)
NOT_FOUND = re.compile(r"(?m)(?:^|: )([^\s/:]+): (?:command )?not found\s*$")


def broken_reason(root, code, output):
    """Why a failing check could not run at all, or None. A missing program file or module is not broken: a new
    program's check fails that way until the code exists (a real red). A command name with no path that the shell
    cannot find, a file that is not executable (exit 126), a sandbox denial or a failed mktemp is broken."""
    if code == 126:
        return "the shell could not run the command (exit 126: not executable)"
    for pattern, why in BROKEN_CHECK:
        if pattern.search(output or ""):
            return why
    m = NOT_FOUND.search(output or "")
    if m and code == 127:
        return f"command {m.group(1)!r} not found"
    return None


def _broken_first_guard(root, slug, results):
    """Rule red-broken-check, at the first verify: a failing check that could not run at all is not red, and once
    red.json is written its frozen check could not be fixed (adv-duration-format and four history runs on 0.24.14).
    Refused before anything is written, so the check can be repaired."""
    d = _dir(root, slug)
    if (d / "red.json").exists() or (_state(d / "evidence.json", {}) or {}).get("red") or not rule_on("red-broken-check"):
        return
    broken = [(r["id"], why) for r in results if r["status"] == "failing"
              for why in [broken_reason(root, r["exit_code"], r["output_tail"])] if why]
    if broken:
        raise ValueError("first verify refused: a check could not run, so its failure says nothing about the code:\n  "
                         + "\n  ".join(f"{cid}: {why}" for cid, why in broken)
                         + "\nFix the check command in task.toml (a human criterion keeps its text), then run `herd "
                         "verify` again. If the code it tests does not exist yet, make the check fail on an assertion, "
                         "not on the import. Do not change code yet. Nothing was written")


def _fix_first_guard(root, slug, task, results):
    """Rule fix-red-passed, at the first verify of a fix task with no regression suite: no check passes, so nothing
    guards the existing behaviour. Refused before red.json is written, so the task can still add the guard (in the
    0.24.12 eval the refusal came only at `herd done`, after red.json was frozen, and nothing could clear it)."""
    d = _dir(root, slug)
    ran = [r for r in results if r["status"] != "unchecked"]
    if (task.get("route") != "fix" or not ran or any(r["status"] == "passing" for r in ran)
            or (d / "red.json").exists() or (_state(d / "evidence.json", {}) or {}).get("red")
            or not rule_on("fix-red-passed") or suite_guards(root, slug)):
        return
    raise ValueError("first verify refused: fix route: no check passes now, so nothing guards the behaviour the fix "
                     "must keep, and this project has no regression suite for `herd done` to run. Add a check that "
                     "passes before the fix: the tests of the module you change, without the new failing test "
                     "(pytest -k 'not <its name>', or a unittest class or test name). Do not change code yet; run "
                     "`herd verify` again. Nothing was written")


FIX_NOT_SHOWN = ("fix route: no check failed at the first verify, so the fix is not shown to change anything. If the code "
                 "came first, show it now, on the finished work: `herd note --late-red \"<why>\"`, `herd verify`, then "
                 "`herd verify --counter`, which runs C1 in a copy with the fix (it must pass) and in one with the old "
                 "code (it must fail)")


def _fix_shown_late(root, slug, ev):
    """Whether a `herd verify --counter` of this evidence proved C1 (see counter_check) and a late-red note says why
    the code came first. pytest-7236 and sympy-19954 on 0.24.15 had shown both by hand and could not record it."""
    rec = counter_record(root, slug, ev) or {}
    return "C1" in (rec.get("proven") or []) and any(n["kind"] == "late-red" for n in load_notes(root, slug))


def _fix_problems(root, slug, ev):
    """The fix route's refusals (group fix-route): the diff limit and the two red checks. With a regression suite at
    `herd done` no passing check is needed at the first verify: the suite guards the existing behaviour."""
    out, size, red = [], ev.get("fix_size"), ev.get("red") or {}
    if rule_on("fix-diff-limit"):
        if size is None:
            out.append(f"fix route: the size of the change cannot be told (no commit at herd init). Finish as a "
                       f"standard task: herd reopen --standard {slug}")
        elif _fix_over(size):
            out.append(_fix_limit_line(slug, size))
    if red and red.get("failed") == 0 and rule_on("fix-red-failed") and not _fix_shown_late(root, slug, ev):
        out.append(FIX_NOT_SHOWN)
    if (red and red.get("total", 0) - red.get("failed", 0) == 0 and rule_on("fix-red-passed")
            and not suite_guards(root, slug)):
        out.append("fix route: no check passed at the first verify; add one that guards the existing behaviour "
                   "(the tests of the module you change)")
    return out


def already_failing_lines(ev):
    """On the fix route, the agent-proposed checks but C1 that failed at the first verify, before the fix, and still
    fail: the cause may be the environment, and such a check may be narrowed (requests-5414 on 0.24.15 stopped here)."""
    if ev.get("route") != "fix":
        return []
    before = set((ev.get("red") or {}).get("failing_ids") or [])
    return [f"{r['id']} failed before the fix too: if the tests it fails on cannot run in this environment (no network, "
            "a missing module), leave those tests out of its check; it is agent-proposed, so its check may change"
            for r in ev["results"] if r["status"] == "failing" and r["source"] == "agent-proposed" and r["id"] != "C1"
            and r["id"] in before and (ev.get("fix_size") or {}) and any(ev["fix_size"].values())]


def _owned_by(start, log):
    """Whether a session log is one that start.json names: the `session` that ran `herd init`, or one of the
    `sessions` that ran `herd reopen`. Symlinks are resolved; a path that is not one (a NUL byte) never matches."""
    extra = start.get("sessions")
    for s in [start.get("session")] + (extra if isinstance(extra, list) else []):
        try:
            if isinstance(s, str) and s and os.path.realpath(s) == os.path.realpath(log):
                return True
        except ValueError:
            continue
    return False


# ---- cli ------------------------------------------------------------------

def _slug_arg(root, args, none_ok=False):
    """Slug from the arguments, the active task, or the only task that exists. With none_ok, no task at all
    (none here, none in another worktree) returns None instead of exiting."""
    slug = args[0] if args else active_slug(root)
    moved = elsewhere(root)
    if slug and slug in moved and not _dir(root, slug).exists():
        sys.exit(f"task {slug} lives in its worktree {moved[slug]}: work from there "
                 "(Claude Code: EnterWorktree with that path; otherwise cd into it)")
    if slug:
        return slug
    tasks_dir = Path(root) / ".herd" / "tasks"
    tasks = sorted(p.name for p in tasks_dir.iterdir() if (p / "task.toml").exists()) if tasks_dir.exists() else []
    if len(tasks) == 1:
        return tasks[0]
    if tasks:
        sys.exit(f"no active task; pass one of: {', '.join(tasks)}")
    if moved:
        sys.exit("no task in this checkout; tasks started here live in their worktrees: "
                 + ", ".join(f"{k} in {v}" for k, v in moved.items()) + ". Work from there")
    if none_ok:
        return None
    sys.exit("no active task: run `herd init <slug> \"<goal>\"`")


def _red_advice(ran):
    """What to do about a check that did not fail at red. A human criterion's check is frozen by that same verify, and
    `herd done` refuses a changed one, so "tighten it" is advice for the agent's own criteria only (adv-178-terse on
    0.24.15: a criterion that something must stay as it is, tightened as told, then refused)."""
    human = [r["id"] for r in ran if r["source"] == "human" and r["status"] == "passing" and not r.get("zero_tests")
             and not ran_zero_tests(r["output_tail"])]
    others = [r for r in ran if r["id"] not in human and (r["status"] == "passing" or r.get("zero_tests")
                                                          or ran_zero_tests(r["output_tail"]))]
    out = ": tighten the check or fix its command" if others or not human else ""
    if human:
        one = len(human) == 1
        out += (f". {', '.join(human)}: {'this human criterion is' if one else 'these human criteria are'} frozen now, "
                f"so do not change {'its check' if one else 'their checks'}. Behaviour that must stay as it is passes "
                "here rightly: go on. If it is new behaviour, add an agent-proposed criterion whose check fails now")
    return out


USAGE = {
    "init": 'herd init <slug> "<goal>" [--request "<message>"] [--standard | --quick "<check>" | --fix "<check>" | --docs "<check>"] [--worktree] [--branch <name>]   (the route is the one `herd triage` suggests; --standard overrides it)',
    "check": "herd check [slug]",
    "note": 'herd note --found|--fixed [--closes N (the open note it resolves)]|--open --limits <criterion id or none>|--decision|--late-red|--human-change|--owned-changed|--test-change|--tried [--attack bad-input|collision|one-bad-part|recount|refusal|other-reading --check "<command>" [--timeout S] | --covered-by <criterion id> (recount, refusal, other-reading) [--refuses "<command>"] [--example "<command>" [--cases DIR (inside owned/, each {in} a case)] | --expect "<text>" [--expect-changed "<reason>"]]] "text"',
    "detect": "herd detect",
    "preflight": "herd preflight   (report project commands and missing declared environment prerequisites; read-only)",
    "lint": "herd lint [--suggest]   (without --suggest: the PostToolUse hook, reads hook JSON on stdin)",
    "verify": "herd verify [slug] [--verbose] [--fresh] [--red] [--only <id>] [--counter]   (an unchanged tree runs no check "
              "unless --fresh; --counter: run the checks with the task's code put back as at init (issue #422); "
              "--red: before any code, exit 0 only if every check fails; "
              "--only: run one criterion or attack, write nothing; refreshes the task's PR description)",
    "status": "herd status [slug] [--json]   (--json: the stop record, or null)",
    "design-brief": "herd design-brief   (the second look, answered in the task's ANSWERS.md before the attacks)",
    "design-hook": "herd design-hook   (the subagent lifecycle hook for designers, judges and reviewers, reads hook JSON on stdin)",
    "judge-brief": "herd judge-brief   (for the herd-judge: runs the original of each changed test the task wrote before "
                   "red on the finished work, in a copy, and prints why it fails)",
    "done": "herd done [slug] [--verbose]",
    "cancel": 'herd cancel [slug] [--reason "text"]',
    "reopen": "herd reopen <slug> [--standard]   (make a finished task active again for this session; `herd done` must pass again; --standard: a fix task becomes a standard task, in place)",
    "pr": "herd pr [slug] [--yes] [--draft] [--milestone NAME]   (push the task's branch, open or update its PR with the evidence; ready only when CI is green)",
    "preinit": "herd preinit   (PreToolUse hook on Bash: before `herd init`, records files the session already edited)",
    "guard": "herd guard   (PreToolUse hook: denies edits to secrets, Herd's state and irreversible commands)",
    "triage": 'herd triage "<text>" [--json]   (a risk line, then the route: fix or standard)',
    "rules": "herd rules [--names]   (the refusals by rule group; --names: the group names only)",
    "resume-brief": "herd resume-brief [slug]   (read-only: whether an unfinished task can be resumed here, and the "
                    "prompt that continues it; exit 1 with the reason when it cannot)",
    "stop-record": "herd stop-record   (the Stop hook: never blocks; with an active task, appends one line to its "
                   "stops.jsonl, reads hook JSON on stdin)",
    "supervise": "herd supervise [--task SLUG] [--json] [--grace S] [--attempts N] [--max-minutes M] "
                 "[--max-cost USD | --max-tokens T] [--acceptance DIR --acceptance-cmd CMD [--acceptance-ids FILE]] [--prompt TEXT] "
                 "-- <agent command...>   (run an agent, then decide from Herd's state, and from hidden acceptance "
                 "tests run in a copy, whether its task is done; `{prompt}` in the command takes --prompt, then each "
                 "retry's brief: exit 0 complete, 1 incomplete, 2 usage, 3 cancelled, 4 stopped by a limit)",
}


def _init_says(root, slug, quick, fix):
    """What `herd init` prints last: the route line, then the next step."""
    start = _state(Path(_dir(root, slug)) / "start.json", {})  # Path: tests mock _dir with a str
    print("Regression baseline: " + herd_regression.describe(start.get("regression")))
    if line := start.get("route_line"):
        print(line)
    if start.get("route") == "fix":
        c1 = (f"write C1's check in .herd/tasks/{slug}/task.toml, which" if fix is None else "C1 is the check, which")
        session = _same_session(start)
        roles = f"design and build in {session}" if session else "Haiku for design and build"
        print(f"created fix task {slug} ({roles}): {c1} must fail at the first verify; add C2 for "
              "the tests of the module you change; run `herd status` and follow its Design and Build lines. Bigger "
              f"than a fix: `herd reopen --standard {slug}`")
    elif start.get("route") == "docs":
        print(f"created docs task {slug}: no design step and no attacks; change only documentation (herd.toml "
              "[docs] code lists docs files that are behaviour). C1 is the check: run `herd verify` and expect it to "
              "fail first. Add a criterion per claim the request makes. Needs code after all: "
              f"`herd reopen --standard {slug}`")
    elif quick is None:
        print(f"created .herd/tasks/{slug}/task.toml (commented template): add criteria with checks, then run `herd check`")
    else:
        print(f"created quick task {slug} with one criterion: run `herd verify` and expect it to fail first")


class UsageError(Exception):
    pass


def _opt(args, flag):
    """Remove `flag value` from args; return (value or None, rest)."""
    if flag not in args:
        return None, args
    i = args.index(flag)
    if i + 1 >= len(args):
        raise UsageError(f"`{flag}` needs a value")
    return args[i + 1], args[:i] + args[i + 2:]


def _note_command(root, args):
    kinds = {"--found": "found", "--fixed": "fixed", "--open": "open", "--tried": "tried",
             "--decision": "decision", "--late-red": "late-red", "--human-change": "human-change",
             "--owned-changed": "owned-changed", "--test-change": "test-change"}
    opts = {}
    for name in ("attack", "check", "timeout", "covered_by", "expect", "expect_changed", "closes", "cases", "limits",
                 *PROGRAM_FLAGS):
        opts[name], args = _opt(args, f"--{name.replace('_', '-')}")
    try:
        opts["timeout"] = None if opts["timeout"] is None else float(opts["timeout"])
    except ValueError:
        raise UsageError(f"`--timeout {opts['timeout']}` was not accepted: it needs a number of seconds")
    flags = [a for a in args if a.startswith("--")]
    rest = [a for a in args if not a.startswith("--")]
    bad = [f for f in flags if f not in kinds] or flags[1:]
    if bad:
        raise UsageError(f"`{bad[0]}` was not accepted: " + ("one kind flag per note, each other flag once"
                         if bad[0] in kinds else "unknown flag, or a repeated one"))
    if not flags:
        raise UsageError(f"no kind flag: give one of {', '.join(kinds)}")
    if len(rest) != 1:
        raise UsageError(f"unexpected argument `{rest[1]}`: quote the text as one argument" if rest
                         else "no note text")
    if kinds[flags[0]] == "open" and opts["limits"] is None:
        raise UsageError("--open needs --limits: the criterion this limit leaves partly unmet (--limits C1), or "
                         "--limits none when it leaves every criterion met; `herd done` refuses while an open note "
                         "limits a human criterion")
    number = add_note(root, _slug_arg(root, []), kinds[flags[0]], rest[0], **opts)
    check = opts["check"]
    for cmd in ([check] if check and vacuous(check) else []) + [opts[k] for k in PROGRAM_FLAGS if opts[k] and vacuous_program(opts[k])]:
            print(f"warning: `{cmd.strip()}` runs no project code, so it does not count for {opts['attack']}",
                  file=sys.stderr)
    about = "" if number is None else f" #{number}" if kinds[flags[0]] == "open" else f", closes open #{number}"
    print(f"noted ({kinds[flags[0]]}{about}): {rest[0]}")


def main(argv):  # noqa: C901
    try:
        root = find_root(Path.cwd())
    except FileNotFoundError:  # the folder was deleted under the process: a hook must still exit 0
        return 0 if argv[:1] and argv[0] in HOOK_VERBS else 1
    cmd, args = (argv[0], argv[1:]) if argv else ("status", [])
    if cmd in ("help", "-h", "--help"):
        print(__doc__ + "\nCommands:\n" + "\n".join(f"  {u}" for u in USAGE.values()))
        return 0
    if cmd not in USAGE:
        print(f"herd: unknown command `{cmd}`; run `herd help`", file=sys.stderr)
        return 2
    if cmd in ("supervise", "resume-brief"):
        import herd_supervise
        return (herd_supervise.main if cmd == "supervise" else herd_supervise.brief_main)(sys.modules[__name__], root,
                                                                                         args)
    try:
        if cmd == "init":
            standard = "--standard" in args
            args = [a for a in args if a != "--standard"]
            quick, args = _opt(args, "--quick")
            fix, args = _opt(args, "--fix")
            docs, args = _opt(args, "--docs")
            request, args = _opt(args, "--request")
            branch, args = _opt(args, "--branch")
            worktree = "--worktree" in args
            args = [a for a in args if a != "--worktree"]
            if len(args) != 2:
                raise UsageError
            if branch is not None:
                check_branch_option(root, branch, worktree)
            route = "standard" if standard else "auto"
            if worktree:
                path, base, left, source = init_worktree(root, args[0], args[1], quick_check=quick, request=request,
                                                         branch=branch, fix_check=fix, route=route, docs_check=docs)
                print(f"created worktree {path} on branch {branch or 'herd/' + args[0]}, cut from {base}. Work from there: in Claude "
                      "Code, EnterWorktree with that path; otherwise cd into it. Run every herd command from it.")
                if left:
                    print(f"warning: uncommitted changes in {base} were not carried into the worktree", file=sys.stderr)
                if source:
                    print(f"request: from {source}")
                _init_says(path, args[0], quick, fix)
                return 0
            check_worktree_rule(root, args[0], branch)
            source = init_task(root, args[0], args[1], quick_check=quick, request=request, fix_check=fix, route=route,
                               docs_check=docs)
            if source:
                print(f"request: from {source}")
            if _git(root, "rev-parse", "--git-dir") and not _git(root, "check-ignore", "--", ".herd/"):
                try:
                    _ignore_locally(root, [".herd/"])
                except PermissionError:
                    if os.environ.get("HERD_HOST") != "codex" and not _hook_free_package():
                        raise
                    print("warning: could not add .herd/ to Git's local exclude file; stage only task files",
                          file=sys.stderr)
            base, warn = task_branch(root, args[0], branch)
            if base:
                print(f"switched to new branch {branch or 'herd/' + args[0]}, cut from {base}")
            if warn:
                print(f"warning: {warn}", file=sys.stderr)
            _init_says(root, args[0], quick, fix)
        elif cmd == "check":
            return _check_command(root, _slug_arg(root, args))
        elif cmd == "note":
            try:
                _note_command(root, args)
            except CloseRefused:
                raise
            except ValueError as e:  # refused by add_note: it names the flag; show the usage too
                raise UsageError(str(e)) from None
        elif cmd == "preflight":
            if args:
                raise UsageError
            return herd_preflight.command(root)
        elif cmd == "detect":
            print(json.dumps(herd_detect.detect(root), indent=2))
        elif cmd == "lint":
            if "--suggest" in args:
                print(suggest_lint(root))
            else:
                try:
                    out = lint(_hook_input())
                except Exception as e:  # noqa: BLE001 - a hook must never break the session
                    out = None
                    print(f"herd lint: skipped after an error: {e!r}"[:300].replace("\n", " "), file=sys.stderr)
                if out:
                    print(json.dumps(out))
        elif cmd == "verify" and "--counter" in args:
            rec = counter_check(root, _slug_arg(root, [a for a in args if a != "--counter"]))
            print(f"put back {len(rec['reverted'])} code file{'s' * (len(rec['reverted']) != 1)} as at `herd init`; "
                  f"{len(rec['passes_without'])} of {len(rec['checks'])} checks still pass without the change")
            for x in rec["checks"]:
                print(f"  {x['id']} {'passes without the change' if x['exit_code'] == 0 else 'fails without it'}")
        elif cmd == "verify":
            only, args = _opt(args, "--only")
            if only is not None and "--red" in args:
                print("herd: `--only` cannot be used with `--red`: --red runs every check once, before any code", file=sys.stderr)
                return 1
            if only is not None:
                ok, lines = verify_only(root, _slug_arg(root, [a for a in args if a not in ("--verbose", "--fresh")]), only)
                print("\n".join(lines))
                return 0 if ok else 1
            verbose, fresh, red = "--verbose" in args, "--fresh" in args, "--red" in args
            slug = _slug_arg(root, [a for a in args if a not in ("--verbose", "--fresh", "--red")])
            with git_state_once():  # verify reads git state once; the hints below reuse that read
                ev = None if fresh else unchanged_evidence(root, slug)
                kept = bool(ev)
                if ev:
                    print(f"unchanged since the verify at {ev['at']}: no check run, evidence kept "
                          "(`herd verify --fresh` runs every check)")
                else:
                    ev = verify(root, slug, refreeze=not red)
                s = ev["summary"]
                took = "" if kept else f" (checks took {ev['seconds']:.1f} s)"  # a skipped verify ran nothing
                print(f"{s['passing']} passing, {s['failing']} failing, {s['unchecked']} unchecked{took}")
                for line in [] if kept else slow_lines(ev):
                    print(f"  {line}")
                for r in ev["results"]:  # by default only what needs attention
                    zero = " (ran zero tests)" if r.get("zero_tests") else ""
                    if verbose or r["status"] != "passing" or zero:
                        print(f"  {r['id']} {r['status']}{zero}: {r['text']}")
                words = {"failing": "failing", "zero": "passing (ran zero tests)", "vacuous": "runs no project code",
                         "nocheck": "has no command", "na": "n/a", "passing": "passing"}
                states = _attack_states(ev.get("attacks"))
                for name, (state, what) in states.items():  # attacks like criteria: only what needs attention
                    if verbose or state != "passing":
                        print(f"  attack {name} {words[state]}: {what}")
                if ev.get("warnings"):  # one line here; the full list is in the report (`herd status`)
                    w = ev["warnings"]
                    print(f"  {len(w)} herd check warning{'s' if len(w) != 1 else ''}: {w[0]}"
                          + (" (and more: `herd check` lists them)" if len(w) > 1 else ""))
                for line in [] if red else already_failing_lines(ev):
                    print(f"  {line}")
                for cid in flaky_open(ev, ev.get("notes") or []):
                    print(f"  {cid} is flaky: it passed and failed on the same work; `herd done` refuses until "
                          f"`herd note --fixed \"{cid}: <the cause>\"`")
                for cid in ev.get("escalate") or []:
                    print(f"  {cid} failed {ESCALATE_AFTER} times in a row: ask the human one question (see the run skill)")
                refresh_pr(root, slug)
                if red:  # red first, before any code: every check must fail; attacks may fail too, so they do not count
                    herd_review.prompt(sys.modules[__name__], root, slug)
                    ran = [r for r in ev["results"] if r["status"] != "unchecked"]
                    # ponytail: a failing check's zero-test line is read from its output tail only
                    wrong = [f"{r['id']} already passes" for r in ran if r["status"] == "passing" and not r.get("zero_tests")]
                    wrong += [f"{r['id']} ran zero tests" for r in ran if r.get("zero_tests") or ran_zero_tests(r["output_tail"])]
                    if not ran:
                        wrong = ["no criterion has a check"]
                    if wrong and rule_on("red-not-met"):
                        print(f"red first not met: {'; '.join(wrong)}{_red_advice(ran)}")
                        return 1
                    early = (ev.get("red") or {}).get("code_before")
                    if early and rule_on("red-code-before"):
                        print(f"red first not met: code already existed before the first verify: {', '.join(early[:5])}"
                              + (" and more" if len(early) > 5 else ""))
                        return 1
                    print(f"{len(ran)} of {len(ran)} criteria failing, as expected before the build")
                    if ev.get("route") == "fix" and len(ran) > 1:
                        print("  a check that runs only existing tests should pass here: if it fails on tests that "
                              "cannot run in this environment (no network, a missing module), leave those out of it")
                    return 0
                return 1 if s["failing"] or any(st == "failing" for st, _ in states.values()) else 0
        elif cmd == "status":
            as_json = "--json" in args
            try:
                slug = _slug_arg(root, [a for a in args if a != "--json"], none_ok=True)
            except SystemExit:  # several tasks, or tasks in other worktrees: exit 1 with the message on stderr
                if not as_json:
                    print("\n".join(routing(root)))
                raise
            if slug is None:  # no task at all: a normal state before `herd init`
                if as_json:
                    read_models(root)  # a broken herd.toml still exits 1
                    print("null")
                else:  # the models still say who designs
                    print("\n".join(routing(root)))
                    print('no active task: run herd init <slug> "<goal>"')
                return 0
            stop = load_stop(root, slug)
            if as_json:
                print(json.dumps(stop, indent=2))
                return 0
            ev = load_evidence(root, slug)
            if stop and cancelled(root, slug):  # a record without a cancel is an older Herd's: history, no next step
                print(f"Stopped {stop.get('at')}: {stop.get('reason')}. Next: {stop.get('next')}")
            print(report(ev, load_notes(root, slug)) if ev else "\n".join(
                [f"task {slug}: no evidence yet"]
                + [f"- open #{i}: {n['text']}" if not c else f"- open #{i} (closed at {_note_when(c)}): {n['text']}"
                   for i, n, c in open_notes(load_notes(root, slug))]))
            c = cancelled(root, slug)
            if c:
                print(f"cancelled at {c['at']}" + (f": {c['reason']}" if c["reason"] else ""))
                return 0
            probs = done_problems(root, slug, check_regression=False)  # every rule of herd done but the suite run
            record = regression_baseline(root, slug)
            print("not done: " + "; ".join(probs) if probs else status_line(root, slug, record))
            print("Regression baseline: " + herd_regression.describe(record))
            print("\n".join(([line] if (line := design_line(root, slug)) else []) + routing(root, slug)))
        elif cmd == "done":
            verbose = "--verbose" in args
            slug = _slug_arg(root, [a for a in args if a != "--verbose"])
            regression = {}
            with git_state_once():  # the freshness check and the head refresh share one git read
                probs = done_problems(root, slug, regression_result=regression)
                ev = None if probs else refresh_head(root, slug, load_evidence(root, slug))
            if regression:
                (_dir(root, slug) / "regression.json").write_text(json.dumps(regression, indent=2) + "\n")
            if probs:
                print("not done: " + "; ".join(probs), file=sys.stderr)
                try:  # what the Stop hook's record reads (issue #383)
                    (_dir(root, slug) / "done-refused").write_text(json.dumps({"at": now(), "problems": len(probs)}) + "\n")
                except OSError:
                    pass
                return 1
            if _git(root, "status", "--porcelain", "--", *OWN_FILES).strip():  # work outside a commit, allowed
                print("warning: uncommitted work: the evidence names the commit plus uncommitted changes; "
                      "commit on the task branch if the project allows it", file=sys.stderr)
            notes = load_notes(root, slug)
            ev["design"] = design_line(root, slug)
            counter = counter_record(root, slug, ev)
            if counter:
                ev["counter_passes"] = counter.get("passes_without") or ["none"]
            record = regression_baseline(root, slug)
            how = (regression.get("baseline") or {}).get("how")
            summary = ("all baseline passes retained" + (f" ({how})" if how else "") if regression.get("status") == "recorded"
                       else ("not checked (rule disabled)" if not rule_on("regression")
                             else herd_regression.describe(record).replace("not-checked", "not checked", 1)))
            text = report(ev, notes) + "\nRegression check: " + summary + "\n"
            with lifecycle_lock(root):  # a cancel that landed during the checks wins (issue #431)
                c = cancelled(root, slug)
                if c:
                    print(f"not done: task {slug} was cancelled at {c.get('at')} while herd done ran; "
                          "nothing was written", file=sys.stderr)
                    return 1
                if issues := herd_review.problems(sys.modules[__name__], root, slug, ev):
                    print("not done: " + "\n".join(issues), file=sys.stderr)
                    return 1
                if review := herd_review.summary(sys.modules[__name__], root, slug):
                    text += review + "\n"
                (_dir(root, slug) / "evidence.md").write_text(text)
                if active_slug(root) == slug:  # a later task's pointer stays, and with it its guard (issue #431)
                    (root / ".herd" / "active").unlink(missing_ok=True)
            if verbose:
                print(text)
            ev["regression_summary"] = summary
            proven = sum(r["status"] == "passing" and not r.get("zero_tests") for r in ev["results"])
            print(f"done: evidence is fresh and passing ({proven} of {len(ev['results'])} criteria proven)")
            print(f"report: {(_dir(root, slug) / 'evidence.md').relative_to(root)}")
            print("final report (paste it as written):")
            print("\n".join(final_report(root, slug, ev, notes)))
            if (_dir(root, slug) / "pr").exists():  # a PR exists: its description must show the final evidence
                try:
                    print(f"pr: description updated with the final evidence: {open_pr(root, slug, yes=True)}")
                except CiBlocked as e:  # the description was updated; only the ready mark is held back
                    print(f"warning: {e}", file=sys.stderr)
                except ValueError as e:
                    print(f"warning: the pull request still shows older evidence ({e}); run `herd pr` again",
                          file=sys.stderr)
        elif cmd == "pr":
            slugs, yes, draft, milestone = pr_args(args)
            slug = _slug_arg(root, slugs)
            print(open_pr(root, slug, yes, draft, milestone))
            probs = problems(root, slug)
            if probs:
                print("warning: the pull request shows evidence that is not done: " + "; ".join(probs), file=sys.stderr)
        elif cmd == "cancel":
            reason, args = _opt(args, "--reason")
            slug = _slug_arg(root, args)
            cancel_task(root, slug, reason or "")
            print(f"cancelled {slug}: its files stay in .herd/tasks/{slug}/")
        elif cmd == "reopen":
            standard = "--standard" in args
            args = [a for a in args if a != "--standard"]
            if len(args) != 1:
                raise UsageError
            slug = _slug_arg(root, args)
            session = reopen_task(root, slug, standard=standard)
            if standard:
                print(f"converted fix task {slug} to a standard task: criteria, red, frozen and evidence files are kept, "
                      "the diff limit no longer applies, and the route line of task.toml says standard (the evidence is "
                      "stale until the next verify). Run `herd status`, then `herd verify`")
            else:
                same_session = _same_session(_state(_dir(root, slug) / "start.json", {}))
                print(f"reopened {slug}" + ("" if session or same_session else " (this session's log is not known: the design hook "
                      "may not count it)") + ": make your changes, then `herd verify` and `herd done`")
        elif cmd == "preinit":  # PreToolUse hook on Bash: must never break or slow the session
            try:
                preinit(_hook_input(globals().get("PREINIT_RAW")))  # read by the fast path at the top of this file
            except Exception:  # noqa: BLE001 - a hook that fails must not stop the agent's command
                pass
        elif cmd == "guard":  # PreToolUse hook: an error allows the action, with one stderr line
            try:
                hook = _hook_input(globals().get("GUARD_RAW"))
                found = guard_root(hook)
                out = guard(found, hook)
                if out:
                    print(json.dumps(out))
            except Exception as e:  # noqa: BLE001 - a hook must never break the session
                print(f"herd guard: allowed after an error: {e!r}"[:300].replace("\n", " "), file=sys.stderr)
        elif cmd == "stop-record":  # Stop hook (issue #383): never blocks; an error records nothing, with one stderr line
            try:
                import herd_supervise
                herd_supervise.stop_record(sys.modules[__name__], _hook_input())
            except Exception as e:  # noqa: BLE001 - a hook must never break the session
                print(f"herd stop-record: nothing recorded after an error: {e!r}"[:300].replace("\n", " "), file=sys.stderr)
        elif cmd == "design-brief":
            if args:
                raise UsageError(f"unexpected argument `{args[0]}`")
            print(DESIGN_BRIEF)
        elif cmd == "judge-brief":
            if args:
                raise UsageError(f"unexpected argument `{args[0]}`")
            print(herd_redtests.brief(sys.modules[__name__], root, _slug_arg(root, [])))
        elif cmd == "design-hook":  # SubagentStop hook: an error records nothing, with one stderr line
            try:
                hook = _hook_input()
                if hook:  # no input: nothing to record
                    design_hook(find_root(Path(str(hook.get("cwd") or root))), hook)
                    if os.environ.get("HERD_HOST") == "codex" and hook.get("hook_event_name") == "SubagentStop":
                        print("{}")
            except Exception as e:  # noqa: BLE001 - a hook must never break the session
                print(f"herd design-hook: nothing recorded after an error: {e!r}"[:300].replace("\n", " "), file=sys.stderr)
        elif cmd == "rules":
            return rules_command(args)
        elif cmd == "triage":
            as_json = "--json" in args
            text = " ".join(a for a in args if a != "--json")
            toml_path = root / "herd.toml"
            rec = herd_triage.build_record("task", 0, text, {}, toml_path.read_text() if toml_path.exists() else "")
            risk = rec["risk"]
            why = ", ".join(risk["floor_rules"]) or "default: no path rule matched"
            if rec.get("status") == "fallback":  # never hide a broken config behind the default
                why = f"fallback: {rec.get('cause')}; check herd.toml"
            route, route_why = suggested_route(root, rec)  # the structure of the repository, not the words
            if as_json:
                print(json.dumps(rec | {"route": route}, indent=2))
            else:
                print(f"risk: {risk['effective']} ({why})\nroute: {route} ({route_why})")
    except UsageError as e:
        if str(e):
            print(f"herd: {e}", file=sys.stderr)
        print(f"herd: usage: {USAGE[cmd]}", file=sys.stderr)
        return 1
    except (ValueError, FileNotFoundError) as e:
        print(f"herd: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
