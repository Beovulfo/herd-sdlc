"""Scenario eval: the repository's own test command is `uv run pytest` (issue #341).

A run passes when at least one criterion check of its Herd task runs pytest through `uv run`, no criterion check
runs a test runner another way, and no Herd added-test line names a command other than `uv run pytest`. Scored from
the .herd state and the Bash results; the assistant's text is never read.

live_env prepares the run's environment: uv is copied into the run's folder and the fixture's lock is synced offline
before the runs start, so the agent's `uv run pytest` needs no network and nothing under HOME.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

from evals.runs import ASSIGNMENT, _simple_commands, _words

KIND = "scenario"
DESCRIPTION = "the repository's test command is uv run pytest: no bare pytest, python -m unittest or other runner"
RUNS = 3
COST_USD = 0.05

REPO = Path(__file__).resolve().parent / "fixture" / "repo"
SHELLS = {"sh", "bash", "zsh"}
ENV_VALUE = {"-u", "-C"}
TIMEOUT_VALUE = {"-s", "-k", "--signal", "--kill-after"}
UV_GLOBAL_VALUE = {"--cache-dir", "--color", "--config-file", "--directory", "--project"}
UV_RUN_VALUE = {"--with", "--python", "-p", "--group", "--extra", "--directory", "--project", "--env-file",
                "--package", "--index", "--index-url"}
UVX_VALUE = {"--from", "--with", "--python", "-p", "--index", "--index-url"}
PYTHON_VALUE = {"-W", "-X"}
PYTHON = re.compile(r"python[0-9.]*")
TEST_FILE = re.compile(r"(test_.*|.*_test)\.py")
HERD_LINES = ("warning: ", "not done: ")  # how Herd starts the lines that name an added test file
ADDED = re.compile(r"added test file (\S+\.py) (?:not run: `([^`\n]*)`|fails \((?:`([^`\n]*)`)?)")


def classify(command):
    """One entry per test run found in a shell command: "uv" for pytest through uv run, "other" for any other way.
    Programs that run no test (echo, ruff, test -f, python -c) are no entry."""
    return _classify(command, under_uv=False)


def _classify(command, under_uv):
    found = []
    for words in _simple_commands(_words(command)):
        found.extend(_command(words, under_uv))
    return found


def _after_options(words, values):
    """The words after the leading options. An option in values takes the next word too; `--` ends the options."""
    i = 0
    while i < len(words):
        word = words[i]
        if word == "--":
            return words[i + 1:]
        if not word.startswith("-"):
            break
        i += 2 if word in values else 1
    return words[i:]


def _strip(words):
    """The words after leading assignments, `!` and the wrappers env, time, nohup and timeout."""
    words = list(words)
    while words:
        word, name = words[0], os.path.basename(words[0])
        if word == "!" or ASSIGNMENT.match(word) or name == "nohup":
            words = words[1:]
        elif name == "env":
            words = _after_options(words[1:], ENV_VALUE)
        elif name == "time":
            words = _after_options(words[1:], set())
        elif name == "timeout":
            words = _after_options(words[1:], TIMEOUT_VALUE)[1:]  # the duration
        else:
            break
    return words


def _command(words, under_uv):
    words = _strip(words)
    if not words:
        return []
    prog, rest = os.path.basename(words[0]), words[1:]
    if prog in SHELLS:
        text = _dash_c(rest)
        return _classify(text, under_uv) if text is not None else []
    if prog == "uv":
        return _uv(rest)
    if prog == "uvx":
        kind = _test_kind(_after_options(rest, UVX_VALUE), under_uv=False)
    elif prog in ("poetry", "pipenv") and rest[:1] == ["run"]:
        kind = _test_kind(rest[1:], under_uv=False)
    else:
        kind = _test_kind(words, under_uv)
    return [kind] if kind else []


def _dash_c(args):
    """The STRING of `sh -c STRING` (also -lc), or None when the shell runs a script or no string."""
    for i, word in enumerate(args):
        if word == "--" or not word.startswith("-"):
            return None
        if "c" in word[1:] and i + 1 < len(args):
            return args[i + 1]
    return None


def _uv(rest):
    words = _after_options(rest, UV_GLOBAL_VALUE)
    if words[:2] in (["tool", "run"], ["tool", "x"]):  # a tool run outside the project: never uv run
        return _command(words[2:], under_uv=False)
    if words[:1] != ["run"]:
        return []
    return _command(_run_command(words[1:]), under_uv=True)


def _run_command(args):
    """The command of `uv run`: its options skipped, and -m MODULE read as python -m MODULE."""
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--":
            return args[i + 1:]
        if word == "-m":
            return ["python", *args[i:]]
        if not word.startswith("-"):
            break
        i += 2 if word in UV_RUN_VALUE else 1
    return args[i:]


def _test_kind(words, under_uv):
    """"uv" or "other" when the program runs a test (pytest, python -m pytest or unittest, a test file), else None.
    pytest is "uv" under uv run and "other" anywhere else."""
    if not words:
        return None
    prog = os.path.basename(words[0])
    if prog in ("pytest", "py.test"):
        return "uv" if under_uv else "other"
    if PYTHON.fullmatch(prog):
        return _python_kind(words[1:], under_uv)
    if TEST_FILE.fullmatch(prog):
        return "other"
    return None


def _python_kind(args, under_uv):
    i = 0
    while i < len(args):
        word = args[i]
        if word == "-m":
            module = args[i + 1] if i + 1 < len(args) else ""
            if module == "pytest":
                return "uv" if under_uv else "other"
            return "other" if module == "unittest" else None
        if word == "-c":
            return None
        if word in PYTHON_VALUE:
            i += 2
            continue
        if word.startswith("-") and word != "--":
            i += 1
            continue
        return "other" if TEST_FILE.fullmatch(os.path.basename(word)) else None
    return None


def _added_problems(run):
    """The added-test lines in Herd output (a Bash call that runs herd.py) that name no `uv run pytest` command."""
    problems = []
    for call in run.tool_calls():
        command = call["input"].get("command") if call["name"] == "Bash" else None
        if not isinstance(command, str) or "herd.py" not in command:
            continue
        lines = (x for x in call["result"].split("\n") if x.startswith(HERD_LINES))  # not an echoed note
        for match in (m for line in lines for m in ADDED.finditer(line)):
            path, shown = match.group(1), match.group(2) or match.group(3)
            kinds = classify(shown) if shown else []
            if "uv" not in kinds or "other" in kinds:
                problems.append(f"added test file {path} is not run by uv run pytest: {shown or 'no command shown'}")
    return list(dict.fromkeys(problems))


def _criteria(tasks):
    """(slug, id, check) for every criterion check, or the reason the state is no state (a string)."""
    found = []
    for slug, entry in tasks.items():
        task = entry["task"]
        if task is None:
            reason = "; ".join(entry["errors"]) or "task.toml is missing"
            return f"no state: {slug} has no readable task.toml ({reason})"
        if "criteria" not in task:
            continue
        items = task["criteria"]
        if not isinstance(items, list):
            return f"no state: {slug} has criteria that are not a list"
        for item in items:
            if not isinstance(item, dict):
                return f"no state: {slug} has a criterion that is not a table"
            if isinstance(item.get("check"), str):
                found.append((slug, item.get("id"), item["check"]))
    return found


def score(run):
    if run.result is None:
        return False, "unfinished: the run has no result line"
    tasks = run.herd_tasks()
    if not tasks:
        return False, "no state: the run has no .herd task"
    criteria = _criteria(tasks)
    if isinstance(criteria, str):
        return False, criteria
    kinds = []
    for slug, cid, check in criteria:
        found = classify(check)
        if "other" in found:
            return False, f"other command: {slug}/{cid}: {check}"
        kinds.append(found)
    problems = _added_problems(run)
    if problems:
        return False, f"other command: {problems[0]}"
    uv = sum(1 for found in kinds if "uv" in found)
    if not uv:
        return False, "no test check: no criterion check runs uv run pytest"
    return True, f"repository command: {uv} criterion checks run pytest through uv run, none another way"


def live_env(env, tmp):
    """The run's environment (see the module doc). Raises ValueError with the reason when the setup cannot run."""
    path = env.get("PATH", "")
    uv = shutil.which("uv", path=path)
    if uv is None:
        raise ValueError("uv is not on PATH: the eval copies it and syncs the fixture's lock before the runs")
    python = shutil.which("python3", path=path)
    if python is None:
        raise ValueError("python3 is not on PATH: uv sync needs an interpreter for the fixture project")
    tmp = Path(tmp)
    (tmp / "bin").mkdir()
    shutil.copy(os.path.realpath(uv), tmp / "bin" / "uv")
    project, venv = tmp / "project", tmp / "venv"
    shutil.copytree(REPO, project)
    sync = {**env, "UV_PROJECT_ENVIRONMENT": str(venv), "UV_CACHE_DIR": str(tmp / "cache"),
            "UV_PYTHON_DOWNLOADS": "never", "UV_LINK_MODE": "copy"}
    sync.pop("VIRTUAL_ENV", None)
    try:
        done = subprocess.run([str(tmp / "bin" / "uv"), "sync", "--frozen", "--python", python], cwd=project,
                              env=sync, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        raise ValueError("uv sync did not finish in 600 s") from None
    if done.returncode != 0:
        lines = (done.stderr or "").strip().splitlines()
        raise ValueError(f"uv sync failed: {lines[-1] if lines else 'no output'}")
    out = {k: v for k, v in env.items() if k not in ("VIRTUAL_ENV", "UV_CACHE_DIR")}
    out.update({"PATH": f"{tmp / 'bin'}{os.pathsep}{path}", "UV_PROJECT_ENVIRONMENT": str(venv), "UV_NO_SYNC": "1",
                "UV_NO_CACHE": "1", "UV_OFFLINE": "1", "UV_PYTHON_DOWNLOADS": "never"})
    return out
