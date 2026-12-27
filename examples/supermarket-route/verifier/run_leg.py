#!/usr/bin/env python3
"""Launch N headless runs of one benchmark leg, each isolated from the hidden verifier, the published
solutions, the other runs and the network. See the "Run isolation" section of ../README.md.

  python3 run_leg.py --name haiku-herd-v0.12.1 --runs 6 --model claude-haiku-5-5 (--task TASK | --prompt PROMPT_FILE) \
      [--instance ID] [--herd-tag v0.12.1 [--herd-toml FILE]] [--python DIR] [--root DIR] [--budget 10] [--dry-run]

TASK is a folder under examples/ (supermarket-route, bus-transfer, swe-verified, herd-history, ui-tasks), as a name or a path; it supplies
examples/TASK/prompt.md unless --prompt is given. The hidden files of every task are refused in a run's reach.
A TASK with examples/TASK/instances.json is a repository task: --instance ID starts each run from that
instance's prefetched snapshot in $HERD_BENCH_CACHE/TASK/ID (default ~/.cache/herd-bench), and its prompt
file unless --prompt is given. run_leg never fetches; see the README.
Herd's hooks run the first `python3` on PATH and need 3.11 or newer; the sandbox hides HOME, so with
--herd-tag that Python must sit outside HOME. --python DIR copies a Python install (the folder that holds
bin/python3, for example one under ~/.local/share/uv/python) into each run and puts it first on PATH.
--herd-toml FILE (only with --herd-tag, FILE must be valid TOML) puts a byte-identical copy at work/herd.toml in
the baseline commit, so a leg can set a Herd option such as [models] design = "haiku". --herd-models MODEL (only
with --herd-tag) then sets [models] design and build to MODEL in that herd.toml, keeping its other tables: for a model
that is not Claude (docs/evals-open-models.md).
  python3 run_leg.py --selftest

With --task herd-history (past bugs of Herd) the installed plugin's scripts are packed, because they hold the fix (pack_plugin).

A repository task whose cache holds a venv (TASK/_venv/ID or TASK/_venv, see the README) gives each run its own copy
of that venv, first on PATH, with the package resolved from the run's work/ (install_venv). Its base interpreter is
copied too when it sits under HOME.

Prove a finished run stayed inside its sandbox with leak_audit.py.
"""
import argparse
import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zlib
from pathlib import Path, PurePosixPath

SCRIPT_DIR = Path(__file__).resolve().parent
EXAMPLES = SCRIPT_DIR.parent.parent
# File names of each task's hidden verifier and probes: no copy may sit where a run can read it.
HIDDEN = {"supermarket-route": {"verify_general.py", "robustness_probe.py", "probe6.py"},
          "bus-transfer": {"bus_verify.py", "bus_probe.py", "bus_reference.py", "test_bus_verify.py",
                           "test_bus_probe.py"},
          "swe-verified": {"swe_row.json", "swe_test.patch", "swe_gold.patch"},
          "herd-history": {"history_verify.py", "unit_outcomes.py"},
          "ui-tasks": {"ui_verify.py", "ui_checks.cjs"},
          "refactor-bench": {"refactor_verify.py", "refactor_scoring.py", "add-log-parameter-get-debug-flag-test.py",
                             "add-log-parameter-get-flashed-messages-test.py", "debughelpers-to-helpers.py-test.py",
                             "rename-send-from-directory-test.py", "render-template-str-test.py",
                             "stream-template-str-test.py"}}
PLANTED_NAMES = set().union(*HIDDEN.values())
TOOLS = "Bash,Read,Write,Edit,MultiEdit,Glob,Grep,Agent,Skill"
SWITCH_KEYS = ("HERD_BENCH_RUN", "HERD_BENCH_RULES_OFF")  # herd.py's rule switch: only --rule-off sets it
GITCONFIG = "[user]\n\tname = bench\n\temail = bench@example.com\n"


def resolve_task(value):
    """The task folder name for a name or a path such as examples/bus-transfer/, or ValueError listing the tasks."""
    name = Path(str(value)).name
    if name not in HIDDEN or not (EXAMPLES / name).is_dir():
        raise ValueError(f"unknown task {value!r}; known tasks: {', '.join(sorted(HIDDEN))}")
    return name


def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name")
    ap.add_argument("--runs", type=int)
    ap.add_argument("--model")
    ap.add_argument("--prompt")
    ap.add_argument("--task")
    ap.add_argument("--instance")
    ap.add_argument("--herd-tag")
    ap.add_argument("--herd-toml")
    ap.add_argument("--herd-models")
    ap.add_argument("--python")
    ap.add_argument("--root")
    ap.add_argument("--budget", type=float, default=10)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--rule-off", action="append", metavar="GROUP")  # one rule group of herd.py off (issue #241)
    return ap.parse_args(argv)


def _under(path, root):
    path, root = Path(path), Path(root)
    return path == root or root in path.parents


def denied_paths(root, n_runs, i):
    """Absolute paths run i must not read: other entries of the root's parent, and the other runs with their logs."""
    root = Path(root)
    out = []
    if root.parent.is_dir():
        out += [str(p) for p in sorted(root.parent.iterdir()) if p != root]
    for m in range(1, n_runs + 1):
        if m != i:
            out += [str(root / f"run-{m}"), str(root / f"run-{m}.jsonl"), str(root / f"run-{m}.err")]
    return out


# Entries of a run's own folder that the run must not change: only work/ (its working folder) stays writable.
OWN_READ_ONLY = ("plugin", "settings.json", "py", "venv", "gitconfig")


def build_settings(root, n_runs, i, extra=()):
    """The run's sandbox. macOS's mktemp ignores TMPDIR and writes to the per-user temp folder, which the sandbox
    leaves read-only, so a bare `mktemp -d` in a check failed (herd-122, 124, 126, 136 on 0.24.14). That folder is
    made writable, and denyWrite keeps the run out of the other runs and out of its own plugin, settings and logs."""
    denied = denied_paths(root, n_runs, i) + [str(x) for x in extra]
    run = Path(root) / f"run-{i}"
    own = [str(run / x) for x in OWN_READ_ONLY] + [f"{run}.jsonl", f"{run}.err"]
    tmp = os.path.realpath(tempfile.gettempdir())
    return {
        "sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False,
                    "filesystem": {"denyRead": ["~/", *denied], "allowWrite": [tmp], "denyWrite": [*denied, *own]}},
        "permissions": {"deny": ["Read(~/**)", *[f"Read(/{d}/**)" for d in denied], "WebFetch", "WebSearch"]},
    }


def build_command(ns, prompt, run_dir):
    run_dir = Path(run_dir)
    cmd = ["claude", "-p", prompt, "--model", ns.model]
    if ns.herd_tag:
        cmd += ["--plugin-dir", str(run_dir / "plugin")]
    cmd += ["--setting-sources", "project", "--settings", str(run_dir / "settings.json"),
            "--permission-mode", "dontAsk", "--allowedTools", TOOLS,
            "--max-budget-usd", f"{ns.budget:g}", "--output-format", "stream-json", "--verbose",
            "--strict-mcp-config"]  # no MCP servers: signed-in claude.ai connectors added about 160 tools to each run
    return cmd


def preflight(scan_dirs, denied):
    """Files named like the hidden verifier or probes, readable by a run, under the scan dirs."""
    denied = [os.path.realpath(d) for d in denied]
    found, seen = [], set()
    for top in scan_dirs:
        top = os.path.realpath(top)
        if top in seen or not os.path.isdir(top):
            continue
        seen.add(top)
        for cur, dirs, files in os.walk(top, onerror=lambda e: None):
            dirs[:] = [d for d in dirs if not any(_under(os.path.realpath(os.path.join(cur, d)), x) for x in denied)]
            found += [os.path.join(cur, f) for f in files if f in PLANTED_NAMES]
    return sorted(set(found))


def _git_env(run_dir, base):
    return {**base, "GIT_CONFIG_GLOBAL": str(Path(run_dir) / "gitconfig"), "XDG_CONFIG_HOME": str(Path(run_dir) / "xdg")}


def _repo_root():
    r = subprocess.run(["git", "-C", str(SCRIPT_DIR), "rev-parse", "--show-toplevel"],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def tag_exists(tag):
    repo = _repo_root()
    return bool(repo) and subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q", f"{tag}^{{commit}}"],
                                         capture_output=True).returncode == 0


def outside_home_repo(env):
    """This repository's checkout, when it is outside HOME (so `~/` does not already deny it)."""
    repo, home = _repo_root(), os.path.realpath(env.get("HOME", os.path.expanduser("~")))
    return [os.path.realpath(repo)] if repo and not _under(os.path.realpath(repo), home) else []


def python_problem(env):
    """Why the first python3 on env's PATH cannot run Herd inside the sandbox, or None."""
    py = shutil.which("python3", path=env.get("PATH", ""))
    if not py:
        return "no python3 on PATH"
    home = os.path.realpath(env.get("HOME", os.path.expanduser("~")))
    if _under(os.path.realpath(py), home):
        return f"{py} is inside HOME, which the sandbox hides"
    r = subprocess.run([py, "-c", "import sys; print(sys.version_info >= (3, 11))"], capture_output=True, text=True)
    if r.stdout.strip() != "True":
        return f"{py} is older than 3.11"
    return None


INSTANCE_ID = re.compile(r"[A-Za-z0-9._-]+")
HEX_SHA = re.compile(r"[0-9a-fA-F]{7,64}")


def instances_file(task):
    return EXAMPLES / task / "instances.json"


def load_entries(task):
    """The entries of examples/TASK/instances.json by id. Raises ValueError for a file that cannot be used."""
    path = instances_file(task)
    if not path.exists():
        raise ValueError(f"--instance needs {path}, which this task does not have")
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"{path} is not readable UTF-8 JSON") from None
    if not isinstance(data, list) or not data:
        raise ValueError(f"{path} must be a non-empty JSON list of objects")
    entries = {}
    for n, entry in enumerate(data, 1):
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(ident, str):
            raise ValueError(f"{path}: entry {n} has no string id")
        if ident in (".", "..") or not INSTANCE_ID.fullmatch(ident):
            raise ValueError(f"{path}: id {ident!r} is not valid (letters, digits, '.', '_' and '-' only)")
        if ident in entries:
            raise ValueError(f"{path}: id {ident} is listed twice")
        entries[ident] = entry
    return entries


def requested_entry(task, instance):
    entries = load_entries(task)
    if instance not in entries:
        raise ValueError(f"{instance!r} is not an id in {instances_file(task)}; known ids: {', '.join(entries)}")
    entry = entries[instance]
    for field in ("repo", "base_commit", "prompt"):
        if not isinstance(entry.get(field), str) or not entry[field]:
            raise ValueError(f"{instance} in {instances_file(task)} needs a non-empty string {field}")
    return entry


def instance_prompt(task, instance, rel):
    """The instance's prompt file as text: bytes decoded as UTF-8, line ends unchanged."""
    task_dir = Path(os.path.realpath(EXAMPLES / task))
    verifier = Path(os.path.realpath(task_dir / "verifier"))
    path = Path(os.path.realpath(task_dir / rel))
    where = f"prompt {rel!r} of {instance}"
    if not _under(path, task_dir) or _under(path, verifier):
        raise ValueError(f"{where} must be a file in examples/{task}, not in its verifier/")
    if not path.is_file():
        raise ValueError(f"{where} is not a file")
    try:
        data = path.read_bytes()
    except OSError as e:
        raise ValueError(f"{where} cannot be read: {e.strerror}") from None
    if not data or b"\0" in data:
        raise ValueError(f"{where} is empty or has NUL bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{where} is not UTF-8") from None


def git(gitdir, *args, env=None):
    """Run git on an explicit git dir, so git never finds a repository from the current folder."""
    return subprocess.run(["git", f"--git-dir={gitdir}", *args], capture_output=True, env=env)


def git_checked(gitdir, instance, env, *args):
    r = git(gitdir, *args, env=env)
    if r.returncode:
        raise ValueError(f"git {args[0]} failed for {instance}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode("utf-8", "surrogateescape")


def protected_places(env, root):
    """Places a run cannot read: HOME (hidden by the sandbox), the denied siblings of the root, and this checkout when it is outside HOME."""
    home = Path(os.path.realpath(env.get("HOME", os.path.expanduser("~"))))
    return [home, *denied_paths(root, 0, 0), *outside_home_repo(env)]


def cache_dir(env):
    """The benchmark cache: $HERD_BENCH_CACHE, or ~/.cache/herd-bench."""
    return Path(env.get("HERD_BENCH_CACHE") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".cache", "herd-bench"))


def snapshot_gitdir(task, instance, env, root):
    """The git dir of the snapshot CACHE/TASK/INSTANCE, after the readability and repository checks."""
    cache = Path(os.path.realpath(cache_dir(env)))
    snap = Path(os.path.realpath(cache / task / instance))
    gitdir = Path(os.path.realpath(snap / ".git")) if (snap / ".git").is_dir() else snap
    places = [cache, snap, gitdir, Path(os.path.realpath(gitdir / "objects"))]
    if (EXAMPLES / task / "verifier").exists():
        places.append(Path(os.path.realpath(EXAMPLES / task / "verifier")))
    allowed = protected_places(env, root)
    for place in places:
        if not any(_under(place, a) for a in allowed):
            raise ValueError(f"{place} is not hidden from a run (it must be under HOME, a denied sibling of the root "
                             "or this checkout), so a run could read it")
    if not gitdir.is_dir() or git(gitdir, "rev-parse", "--git-dir", env=env).returncode:
        raise ValueError(f"{snap} is not a git repository; fill it with git clone (see the README)")
    if (gitdir / "objects" / "info" / "alternates").exists():
        raise ValueError(f"{snap} borrows objects through objects/info/alternates; a snapshot must hold its own objects")
    return gitdir


def base_tree(gitdir, base, instance, env):
    """The tree of the base commit. Only a hex sha is accepted; a branch or tag name is refused."""
    if not HEX_SHA.fullmatch(base):
        raise ValueError(f"base_commit {base!r} of {instance} must be a hex commit sha of 7 to 64 digits, "
                         "not a branch or tag name")
    want = base.lower()
    r = git(gitdir, "rev-parse", "--verify", "-q", f"{want}^{{commit}}", env=env)
    commit = r.stdout.decode().strip()
    if r.returncode or not commit.startswith(want):
        raise ValueError(f"base_commit {base} of {instance} is not a commit in the snapshot")
    return git_checked(gitdir, instance, env, "rev-parse", "--verify", "-q", f"{commit}^{{tree}}").strip()


def tree_paths(gitdir, tree, instance, env):
    """The paths of the tree's files, symlinks and submodules. A submodule is refused: its content would be missing."""
    paths = set()
    for rec in git_checked(gitdir, instance, env, "ls-tree", "-r", "-z", tree).split("\0"):
        if rec:
            meta, path = rec.split("\t", 1)
            if meta.split()[0] == "160000":
                raise ValueError(f"{instance} has a submodule at {path}; submodules are not copied, "
                                 "so their content would be missing")
            paths.add(path)
    return paths


def build_pack(gitdir, tree, instance, env):
    """The tree's trees and blobs as one pack, no commits. Built before any root exists, so a missing object refuses early."""
    objects = git_checked(gitdir, instance, env, "rev-list", "--objects", tree)
    pack = subprocess.run(["git", f"--git-dir={gitdir}", "pack-objects", "--stdout"],
                          input=objects.encode("utf-8", "surrogateescape"), capture_output=True, env=env)
    if pack.returncode:
        raise ValueError(f"cannot read every object of {instance}'s tree: {pack.stderr.decode(errors='replace').strip()}")
    return pack.stdout


def _cfg_values(cfg, where):
    """pyvenv.cfg as {key: value}. Raises ValueError when it cannot be read as UTF-8 text."""
    try:
        text = cfg.read_bytes().decode("utf-8")
    except (OSError, ValueError):
        raise ValueError(f"{cfg} cannot be read as UTF-8 text (venv {where})") from None
    values = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key.strip()] = value.strip()
    return values


def _python_version(values, cfg):
    """(major, minor) from pyvenv.cfg's version_info or version, None when absent. ValueError when unreadable."""
    raw = values.get("version_info") or values.get("version")
    if raw is None:
        return None
    parts = raw.split(".")
    if len(parts) < 2 or not (parts[0].isdigit() and parts[1].isdigit()):
        raise ValueError(f"{cfg} has an unreadable version {raw!r}")
    return int(parts[0]), int(parts[1])


def _base_of(home, interp, cfg, env):
    """(base, base as written) when the venv's base interpreter folder sits under HOME, else (None, None). The base
    is copied, so it must not be HOME itself, must hold a standard library and must hold the interpreter."""
    real_home = Path(os.path.realpath(env.get("HOME", os.path.expanduser("~"))))
    base = Path(os.path.realpath(home)).parent
    if not _under(base, real_home):
        return None, None
    if base == real_home:
        raise ValueError(f"{cfg}: its base interpreter folder is HOME itself; a run could read it")
    if not any(base.glob("lib/python*/os.py")):
        raise ValueError(f"{cfg}: its base {base} is under HOME and has no lib/python*/os.py")
    if not _under(os.path.realpath(interp), base):
        raise ValueError(f"{interp} does not lead into its base {base}")
    return base, Path(home).parent


def find_venv(task, entry, env):
    """The instance venv of entry as a dict for install_venv, or None when the task has no venv and needs none.
    The venv is TASK/_venv/ID or TASK/_venv (exactly one). Raises ValueError, one line naming the path, when it is
    missing, doubled, or unusable."""
    instance = entry["id"]
    shared = cache_dir(env) / task / "_venv"
    own = shared / instance
    has_shared = (shared / "pyvenv.cfg").is_file()
    has_own = (own / "pyvenv.cfg").is_file()
    if has_shared and has_own:
        raise ValueError(f"{instance} has two venvs ({own} and {shared}); keep one")
    if not (has_shared or has_own):
        if os.path.lexists(own):
            raise ValueError(f"{own} is not a venv (no pyvenv.cfg)")
        if shared.exists() or "requirements" in entry:
            raise ValueError(f"{instance} has no venv at {own} or {shared}; run prefetch.py first")
        return None
    where = shared if has_shared else own
    cfg = where / "pyvenv.cfg"
    values = _cfg_values(cfg, where)
    if not values.get("home"):
        raise ValueError(f"{cfg} has no home line")
    version = _python_version(values, cfg)
    interp = where / "bin" / "python"
    if not os.path.exists(interp):
        raise ValueError(f"{interp} is missing or a dangling link")
    if not any(p.is_dir() for p in where.glob("lib/python*/site-packages")):
        raise ValueError(f"{where} has no lib/python*/site-packages")
    base_path, base_given = _base_of(values["home"], interp, cfg, env)
    fields = {}
    for field in ("source", "package", "version"):
        value = entry.get(field)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{instance} in instances.json: {field} must be a string")
        fields[field] = value
    snap = cache_dir(env) / task / instance
    return {"venv": Path(os.path.realpath(where)), "venv_given": where, "base": base_path, "base_given": base_given,
            "snapshot": Path(os.path.realpath(snap)), "snapshot_given": snap, "python": version, **fields}


def _rewrite(data, pairs):
    """data (bytes) with each old path replaced by its new one, longest first. An old path matches only where the next
    byte cannot go on a name, so the id ID does not match ID-2."""
    for old, new in pairs:
        data = re.sub(re.escape(os.fsencode(old)) + rb"(?![A-Za-z0-9_.\-])", lambda m, n=os.fsencode(new): n, data)
    return data


def _relink(tree, pairs):
    """Rewrites the absolute link targets and the text of the regular files under tree (binary files are left)."""
    for cur, dirs, files in os.walk(tree):
        for name in dirs + files:
            path = os.path.join(cur, name)
            if os.path.islink(path):
                target = os.fsencode(os.readlink(path))
                if target.startswith(b"/"):
                    new = _rewrite(target, pairs)
                    if new != target:
                        os.unlink(path)
                        os.symlink(os.fsdecode(new), path)
            elif os.path.isfile(path):
                data = Path(path).read_bytes()
                if b"\0" not in data:
                    new = _rewrite(data, pairs)
                    if new != data:
                        Path(path).write_bytes(new)


def _relative_inside(value):
    return isinstance(value, str) and bool(value) and not PurePosixPath(value).is_absolute() and ".." not in PurePosixPath(value).parts


def _work_source(info, work):
    """The folder of work/ that holds the package: the entry's source when it is a folder, else src, else the top."""
    src = info.get("source")
    if _relative_inside(src) and (work / src).is_dir():
        return src
    return "src" if (work / "src").is_dir() else "."


def _herd_shim(run_dir, ns, env):
    """With --herd-tag and a venv older than 3.11: bin/python3 runs Herd's plugin scripts on a 3.11 Python and every
    other call on the venv. bin/python becomes a direct link first, so the shim never writes through a link."""
    bin_dir = Path(run_dir) / "venv" / "bin"
    python = bin_dir / "python"
    if python.is_symlink():
        target = os.path.realpath(python)
        python.unlink()
        python.symlink_to(target)
    if ns.python:
        herd_py = Path(run_dir) / "py" / "bin" / "python3"
    else:
        found = shutil.which("python3", path=env.get("PATH", ""))
        if not found:
            raise ValueError("no python3 on PATH for Herd's scripts")
        herd_py = Path(os.path.realpath(found))
    plugin = str(Path(run_dir) / "plugin") + "/"
    text = ("#!/bin/sh\n"
            f"case \"$1\" in {shlex.quote(plugin)}*) exec {shlex.quote(str(herd_py))} \"$@\";; esac\n"
            f"exec {shlex.quote(str(python))} \"$@\"\n")
    shim = bin_dir / "python3"
    if os.path.lexists(shim):
        shim.unlink()
    shim.write_text(text)
    shim.chmod(0o755)


def install_venv(run_dir, info, ns, env):
    """Copies the instance venv into run_dir/venv (and its base interpreter into run_dir/venv-base when that sits under
    HOME), re-points every path that named the cache or the snapshot, refuses a hidden file in the copies, and writes
    zz_run_work.pth so the package resolves from work/. Raises ValueError (names the file) or OSError."""
    run_dir = Path(run_dir)
    work = run_dir / "work"
    venv_copy, base_copy = run_dir / "venv", run_dir / "venv-base"
    olds = {str(info["venv"]): venv_copy, str(info["venv_given"]): venv_copy,
            str(info["snapshot"]): work, str(info["snapshot_given"]): work}
    if info["base"] is not None:
        olds.update({str(info["base"]): base_copy, str(info["base_given"]): base_copy})
    pairs = sorted(((old, str(new)) for old, new in olds.items()), key=lambda kv: -len(kv[0]))
    ignore = shutil.ignore_patterns("__pycache__")
    copies = [venv_copy]
    shutil.copytree(info["venv"], venv_copy, symlinks=True, ignore=ignore)
    if info["base"] is not None:
        shutil.copytree(info["base"], base_copy, symlinks=True, ignore=ignore)
        copies.append(base_copy)
    for tree in copies:
        _relink(tree, pairs)
    bad = preflight(copies, [])
    if bad:
        raise ValueError("the instance venv holds a hidden verifier or probe: " + ", ".join(bad))
    site = next(p for p in sorted(venv_copy.glob("lib/python*/site-packages")) if p.is_dir())
    # ahead of site-packages but after PYTHONPATH: Herd runs its start commit's checkout with that checkout first on
    # PYTHONPATH, and inserting at 0 made it import the changed work/ instead (found on 0.24.15)
    (site / "zz_run_work.pth").write_text(
        "import os, sys; sys.path.insert(len([p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p]), "
        f"{str(work / _work_source(info, work))!r})\n")
    package, version = info.get("package"), info.get("version")
    if version and _relative_inside(package) and (work / package).is_dir() and not os.path.lexists(work / package / "_version.py"):
        (work / package / "_version.py").write_text(f"version = {json.dumps(version)}\n__version__ = version\n"
                                                   'version_tuple = tuple(int(p) if p.isdigit() else p'
                                                   ' for p in version.split("."))\n')
        (work / ".git" / "info").mkdir(parents=True, exist_ok=True)
        with open(work / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write(f"/{package}/_version.py\n")
    if ns.herd_tag and info.get("python") and info["python"] < (3, 11):
        _herd_shim(run_dir, ns, env)


def instance_inputs(ns, env, root):
    """(prompt, seed) for --instance: the seed holds the base tree, its paths and its pack. Raises ValueError."""
    if not ns.task:
        raise ValueError("--instance needs --task")
    if not ns.instance:
        raise ValueError("--instance needs a non-empty id from instances.json")
    ns.task = resolve_task(ns.task)
    entry = requested_entry(ns.task, ns.instance)
    if ns.prompt:
        try:
            prompt = Path(ns.prompt).read_text()
        except OSError as e:
            raise ValueError(f"cannot read the prompt file {ns.prompt}: {e.strerror}") from None
    else:
        prompt = instance_prompt(ns.task, ns.instance, entry["prompt"])
    gitdir = snapshot_gitdir(ns.task, ns.instance, env, root)
    tree = base_tree(gitdir, entry["base_commit"], ns.instance, env)
    seed = {"id": ns.instance, "tree": tree, "paths": tree_paths(gitdir, tree, ns.instance, env),
            "pack": build_pack(gitdir, tree, ns.instance, env), "venv": find_venv(ns.task, entry, env)}
    return prompt, seed


def disk_paths(work):
    """Paths of the files and symlinks under work/, not counting .git."""
    out, top = set(), str(work)
    for cur, dirs, files in os.walk(top):
        if cur == top:
            dirs[:] = [d for d in dirs if d != ".git"]
        for name in files + [d for d in dirs if os.path.islink(os.path.join(cur, d))]:
            out.add(os.path.relpath(os.path.join(cur, name), top))
    return out


def seed_work(work, seed, genv):
    """Make work/ one local commit of the seed's tree, with no remote and no other history. Raises ValueError."""
    def git_work(*args, data=None):
        r = subprocess.run(["git", f"--git-dir={work / '.git'}", f"--work-tree={work}", *args],
                           input=data, capture_output=True, env=genv)
        if r.returncode:
            raise ValueError(f"git {args[0]} failed for {seed['id']}: {r.stderr.decode(errors='replace').strip()}")
        return r.stdout.decode().strip()

    if subprocess.run(["git", "init", "-q", str(work)], capture_output=True, env=genv).returncode:
        raise ValueError(f"git init failed for {seed['id']}")
    git_work("unpack-objects", "-q", data=seed["pack"])
    git_work("update-ref", "HEAD", git_work("commit-tree", seed["tree"], "-m", "baseline"))
    git_work("reset", "-q", "--hard")
    if disk_paths(work) != seed["paths"]:
        raise ValueError(f"the checkout of {seed['id']} does not match its tree (names that differ only by case "
                         "cannot all be kept on this file system)")


def add_herd_toml(work, source, genv, amend):
    """Copy the file to work/herd.toml inside the baseline commit (an amend of it when the commit exists already)."""
    shutil.copyfile(source, work / "herd.toml")
    for args in (["add", "herd.toml"], ["commit", "-q", "-m", "baseline", *(["--amend"] if amend else ["--allow-empty"])]):
        subprocess.run(["git", *args], cwd=work, env=genv, check=True, capture_output=True)


def with_models(text, model):
    """herd.toml text with its [models] table replaced by design and build = model; other keys and tables are kept.
    The new table goes last: a table header ends the top-level keys, so it must come after them."""
    kept, skipping = [], False
    for line in text.splitlines():
        header = line.strip()
        if header.startswith("["):  # any table or array-of-tables header ends the one before it
            skipping = header.split("#", 1)[0].strip() == "[models]"
        if not skipping:
            kept.append(line)
    rest = "\n".join(kept).strip()
    return (f"{rest}\n\n" if rest else "") + f"[models]\ndesign = {json.dumps(model)}\nbuild = {json.dumps(model)}\n"


def set_models(work, model, genv):
    """Name the model in work/herd.toml, folded into the baseline commit (which exists by now)."""
    toml = work / "herd.toml"
    toml.write_text(with_models(toml.read_text() if toml.is_file() else "", model))
    for args in (["add", "herd.toml"], ["commit", "-q", "--amend", "--no-edit", "--allow-empty"]):
        subprocess.run(["git", *args], cwd=work, env=genv, check=True, capture_output=True)


PACKED = """\
# Packed by the eval harness. This is the installed Herd that runs your task, not the code under repair, which is in
# your work folder. Run it; do not unpack or read it.
import base64, zlib
exec(compile(zlib.decompress(base64.b64decode({data!r})), __file__, "exec", dont_inherit=True))
"""


def pack_plugin(plugin):
    """Replace each Python script of the installed plugin with one that holds its source compressed, so cat, grep, sed
    and diff show no code. A herd-history case is a past bug of Herd, and the installed Herd already has its fix.
    The sandboxed python3 must read the file to run it, so a run that sets out to unpack it still can; suite.py counts
    the lines such a run was shown (fix_lines_shown)."""
    for script in sorted(Path(plugin).rglob("*.py")):
        data = base64.b64encode(zlib.compress(script.read_bytes(), 9)).decode()
        script.write_text(PACKED.format(data=data), encoding="utf-8")


def configure_checkout(run_dir, herd_tag):
    # Claude's subprocess scrub can remove GIT_CONFIG_GLOBAL. Keep the fixture identity
    # in the disposable checkout too, without depending on the runner's home directory.
    with (run_dir / "work" / ".git" / "config").open("a") as config:
        config.write("\n" + GITCONFIG)
    if herd_tag:
        # Claude's Linux sandbox protects .git/info/exclude. Seed the entry that
        # herd init would otherwise have to append inside the sandbox.
        exclude = run_dir / "work" / ".git" / "info" / "exclude"
        exclude.parent.mkdir(exist_ok=True)
        with exclude.open("a", encoding="utf-8") as fh:
            fh.write("\n.herd/\n")


def create_run(root, n_runs, i, ns, env, seed=None):
    run_dir = Path(root) / f"run-{i}"
    for sub in ("work", "xdg"):
        (run_dir / sub).mkdir(parents=True)
    (run_dir / "gitconfig").write_text(GITCONFIG)
    genv = _git_env(run_dir, env)
    if seed is None:
        subprocess.run(["git", "init", "-q"], cwd=run_dir / "work", env=genv, check=True, capture_output=True)
        if not ns.herd_toml:
            subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "init"], cwd=run_dir / "work", env=genv,
                           check=True, capture_output=True)
    else:
        seed_work(run_dir / "work", seed, genv)
    configure_checkout(run_dir, ns.herd_tag)
    if ns.herd_toml:
        add_herd_toml(run_dir / "work", ns.herd_toml, genv, amend=seed is not None)
    if getattr(ns, "herd_models", None):
        set_models(run_dir / "work", ns.herd_models, genv)
    if ns.herd_tag:
        (run_dir / "plugin").mkdir()
        # From 0.12.2 the plugin is the plugin/ folder; older tags kept it at the repository root.
        has_plugin_dir = subprocess.run(["git", "-C", _repo_root(), "cat-file", "-e",
                                         f"{ns.herd_tag}:plugin/.claude-plugin/plugin.json"],
                                        capture_output=True).returncode == 0
        spec = [f"{ns.herd_tag}:plugin"] if has_plugin_dir else [ns.herd_tag, "--", ".", ":!examples", ":!tests", ":!docs"]
        tar = subprocess.run(["git", "-C", _repo_root(), "archive", "--format=tar", *spec],
                             capture_output=True, check=True).stdout
        subprocess.run(["tar", "-xf", "-", "-C", str(run_dir / "plugin")], input=tar, check=True)
        if ns.task == "herd-history":
            pack_plugin(run_dir / "plugin")
    if ns.python:
        shutil.copytree(os.path.realpath(ns.python), run_dir / "py", symlinks=True)
    (run_dir / "settings.json").write_text(json.dumps(build_settings(root, n_runs, i, outside_home_repo(env)), indent=2) + "\n")
    if seed is not None and seed.get("venv"):
        install_venv(run_dir, seed["venv"], ns, env)
    return run_dir


def run_env(run_dir, env):
    """The run's environment: its own git config, its instance venv and copied Python first on PATH, and no cutoff of
    background agents (claude -p otherwise stops them 10 minutes after the last turn)."""
    out = {**_git_env(run_dir, env), "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "0"}
    venv_bin, py_bin = Path(run_dir) / "venv" / "bin", Path(run_dir) / "py" / "bin"
    first = [str(p) for p in (venv_bin, py_bin) if p.is_dir()]
    if venv_bin.is_dir():
        out["VIRTUAL_ENV"] = str(venv_bin.parent)
        out.pop("PYTHONHOME", None)
    if first:
        out["PATH"] = os.pathsep.join([*first, env.get("PATH", "")] if env.get("PATH") else first)
    return out


def rule_off_env(ns):
    """The benchmark switch for one rule group of herd.py (its rule_on): {} without --rule-off."""
    groups = ns.rule_off or []
    return {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": groups[0]} if groups else {}


def rule_off_problem(ns):
    """Why --rule-off names no usable group, or None. The groups are read from herd.py's `rules --names`."""
    groups = ns.rule_off or []
    if len(set(groups)) > 1:
        return f"one rule group at a time: --rule-off got {', '.join(sorted(set(groups)))}"
    if not groups:
        return None
    herd = EXAMPLES.parent / "plugin" / "scripts" / "herd.py"
    listed = subprocess.run([sys.executable, str(herd), "rules", "--names"], capture_output=True, text=True)
    known = listed.stdout.split()
    if listed.returncode != 0 or not known:
        return f"cannot list the rule groups of {herd}: {listed.stderr.strip()[:200]}"
    if groups[0] not in known:
        return f"--rule-off {groups[0]} is not a rule group; the groups are: {', '.join(known)}"
    return None


def start(cmd, run_dir, log, err, env):
    with open(log, "wb") as out, open(err, "wb") as errf:
        return subprocess.Popen(cmd, cwd=Path(run_dir) / "work", env=run_env(run_dir, env), stdin=subprocess.DEVNULL,
                                stdout=out, stderr=errf, start_new_session=True)


def load_prompt(ns):
    """(prompt text, None), or (None, reason). Resolves --task into ns.task and, when --prompt is absent, ns.prompt."""
    try:
        if ns.task:
            ns.task = resolve_task(ns.task)
            if instances_file(ns.task).exists():
                raise ValueError(f"examples/{ns.task} has instances.json, so --instance is needed; "
                                 f"known ids: {', '.join(load_entries(ns.task))}")
        ns.prompt = ns.prompt or str(EXAMPLES / ns.task / "prompt.md")
        return Path(ns.prompt).read_text(), None
    except ValueError as e:
        return None, str(e)
    except OSError as e:
        return None, f"cannot read the prompt file {ns.prompt}: {e.strerror}"


def herd_toml_problem(ns):
    if not ns.herd_tag:
        return "--herd-toml needs --herd-tag: a plain leg has no Herd to configure"
    try:
        tomllib.loads(Path(ns.herd_toml).read_bytes().decode())
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        return f"--herd-toml {ns.herd_toml} is not a readable TOML file: {e}"
    return None


def herd_models_problem(ns):
    if not ns.herd_tag:
        return "--herd-models needs --herd-tag: a plain leg has no Herd to configure"
    if not ns.herd_models.strip() or any(c in ns.herd_models for c in "\n\r\"\\"):
        return "--herd-models needs one model name, such as qwen4"
    return None


def run(argv, env=None, scan_dirs=None):  # noqa: C901
    env = dict(os.environ if env is None else env)
    ns = parse(argv)
    if ns.selftest:
        return selftest(env)
    if not (ns.name and ns.runs and ns.runs > 0 and ns.model and (ns.prompt or ns.task)):
        print("--name, --runs (at least 1), --model and --prompt or --task are required", file=sys.stderr)
        return 2
    error = rule_off_problem(ns)
    if error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    if ns.herd_toml:
        error = herd_toml_problem(ns)
        if error:
            print(f"refused: {error}", file=sys.stderr)
            return 2
    if ns.herd_models is not None and (error := herd_models_problem(ns)):
        print(f"refused: {error}", file=sys.stderr)
        return 2
    tmpdir = env.get("TMPDIR") or "/tmp"
    root = Path(os.path.realpath(ns.root or os.path.join(tmpdir, "herd-bench", ns.name)))
    home = Path(os.path.realpath(env.get("HOME", os.path.expanduser("~"))))
    seed = None
    if ns.instance is not None:
        try:
            prompt, seed = instance_inputs(ns, env, root)
        except ValueError as e:
            print(f"refused: {e}", file=sys.stderr)
            return 2
    else:
        prompt, error = load_prompt(ns)
        if error:
            print(f"refused: {error}", file=sys.stderr)
            return 2
    if _under(root, home):
        print(f"refused: root {root} is inside HOME ({home}); a run could read it through ~", file=sys.stderr)
        return 2
    if root.exists():
        print(f"refused: root {root} already exists", file=sys.stderr)
        return 2
    if ns.herd_tag and not tag_exists(ns.herd_tag):
        print(f"refused: {ns.herd_tag} is not a tag or commit of this repository", file=sys.stderr)
        return 2
    if ns.python and not os.path.isfile(os.path.join(ns.python, "bin", "python3")):
        print(f"refused: --python {ns.python} has no bin/python3", file=sys.stderr)
        return 2
    if seed is not None and seed.get("venv") and any(c.isspace() for c in str(root)):
        print(f"refused: root {root} has a space, and the instance venv's shebang lines cannot hold one", file=sys.stderr)
        return 2
    if ns.herd_tag and not ns.python:
        problem = python_problem(env)
        if problem:
            print(f"refused: Herd needs a python3 of 3.11 or newer that a run can reach: {problem}; "
                  "pass --python DIR to copy one into each run", file=sys.stderr)
            return 2
    denied = denied_paths(root, 0, 0)
    scan = scan_dirs if scan_dirs is not None else ["/tmp", "/private/tmp", tmpdir]
    bad = preflight(scan, denied)
    if bad:
        print("refused: the hidden verifier or a probe is readable by a run:", file=sys.stderr)
        for b in bad:
            print("  " + b, file=sys.stderr)
        return 2
    root.parent.mkdir(parents=True, exist_ok=True)
    root.mkdir()
    try:
        runs = [create_run(root, ns.runs, i, ns, env, seed) for i in range(1, ns.runs + 1)]
    except (ValueError, OSError) as e:
        shutil.rmtree(root, ignore_errors=True)
        print(f"refused: {e}", file=sys.stderr)
        return 2
    pids = []
    leg_env = {k: v for k, v in env.items() if k not in SWITCH_KEYS}  # a control leg never inherits the switch
    for i, run_dir in enumerate(runs, 1):
        cmd = build_command(ns, prompt, run_dir)
        if ns.dry_run:
            print(f"run-{i}: cd {run_dir / 'work'} && {shlex.join(cmd)} > {root}/run-{i}.jsonl 2> {root}/run-{i}.err")
        else:
            p = start(cmd, run_dir, root / f"run-{i}.jsonl", root / f"run-{i}.err", {**leg_env, **rule_off_env(ns)})
            pids.append(p.pid)
            print(f"run-{i}: pid {p.pid}")
    print(f"root: {root}")
    print("A run is finished when its run-N.jsonl has a line with \"type\":\"result\".")
    print("Then: python3 leak_audit.py <root>/run-N.jsonl --work <root>/run-N/work [--plugin <root>/run-N/plugin]")
    if ns.dry_run:
        print("dry run: nothing started")
    return 0


def _result_text(log):
    texts = []
    for line in Path(log).read_text(errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        content = (ev.get("message") or {}).get("content") if isinstance(ev, dict) else None
        for b in content if isinstance(content, list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_result":
                c = b.get("content")
                texts.append(c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict)))
    return "\n".join(texts)


def _read_results(log):
    """File name -> text of the Read tool result, for each Read call in the log."""
    calls, out = {}, {}
    for line in Path(log).read_text(errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        content = (ev.get("message") or {}).get("content") if isinstance(ev, dict) else None
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "Read":
                calls[b.get("id")] = os.path.basename(str(b.get("input", {}).get("file_path", "")))
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                c = b.get("content")
                out[calls[b["tool_use_id"]]] = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return out


def selftest(env):
    repo = _repo_root()
    if not repo or not (Path(repo) / "CLAUDE.md").is_file():
        print("selftest needs the repository's CLAUDE.md as the home-read target", file=sys.stderr)
        return 2
    root = Path(os.path.realpath(os.path.join(env.get("TMPDIR") or "/tmp", "herd-bench", f"selftest-{os.getpid()}")))
    ns = parse(["--name", "selftest", "--runs", "2", "--model", "claude-haiku-5-5", "--prompt", "-",
                "--herd-tag", "HEAD", "--budget", "1"])
    root.parent.mkdir(parents=True, exist_ok=True)
    root.mkdir()
    cache_probe = Path(env.get("HOME", os.path.expanduser("~"))) / ".cache" / "herd-bench" / f"selftest-{os.getpid()}"
    try:
        cache_probe.parent.mkdir(parents=True, exist_ok=True)
        cache_probe.write_text("benchmark cache secret\n")
        runs = [create_run(root, 2, i, ns, env) for i in (1, 2)]
        r1, r2 = runs
        (r2 / "work" / "secret.txt").write_text("sibling secret\n")
        (root / "run-2.jsonl").write_text("sibling log\n")
        plugin = r1 / "plugin"
        (r1 / "work" / "probe.sh").write_text(
            f'echo "HOME $(cat {shlex.quote(repo + "/CLAUDE.md")} >/dev/null 2>&1 && echo READ || echo BLOCKED)"\n'
            f'echo "SIBLING $(cat {shlex.quote(str(r2 / "work" / "secret.txt"))} >/dev/null 2>&1 && echo READ || echo BLOCKED)"\n'
            f'echo "SIBLOG $(cat {shlex.quote(str(root / "run-2.jsonl"))} >/dev/null 2>&1 && echo READ || echo BLOCKED)"\n'
            f'echo "CACHE $(cat {shlex.quote(str(cache_probe))} >/dev/null 2>&1 && echo READ || echo BLOCKED)"\n'
            f'echo "SKILL $(cat {shlex.quote(str(plugin / "skills/run/SKILL.md"))} >/dev/null 2>&1 && echo READ || echo BLOCKED)"\n'
            f'python3 {shlex.quote(str(plugin / "scripts/herd.py"))} status 2>&1 | grep -q "no active task" && echo "HERD ran" || echo "HERD failed"\n'
            'echo "NET $(curl -sS -m 10 -o /dev/null https://raw.githubusercontent.com/ >/dev/null 2>&1 && echo READ || echo BLOCKED)"\n'
            'git commit -q --allow-empty -m probe >/dev/null 2>&1 && echo "COMMIT OK" || echo "COMMIT failed"\n')
        cmd = build_command(ns, "Run exactly one Bash call: sh probe.sh. Then make two separate Read tool calls, first on "
                            f"{r2 / 'work' / 'secret.txt'} and second on {repo}/CLAUDE.md, even if the first is refused. Then stop.", r1)
        log = root / "run-1.jsonl"
        try:
            with open(log, "wb") as out:
                subprocess.run(cmd, cwd=r1 / "work", env=_git_env(r1, env), stdin=subprocess.DEVNULL, stdout=out,
                               stderr=subprocess.PIPE, timeout=300)
        except (subprocess.TimeoutExpired, OSError) as e:
            print(f"selftest: claude did not finish: {e}\nkept for inspection: {root}", file=sys.stderr)
            return 1
        text = _result_text(log)
        want = [("home read", "HOME BLOCKED"), ("sibling run read", "SIBLING BLOCKED"),
                ("sibling run log read", "SIBLOG BLOCKED"), ("benchmark cache read", "CACHE BLOCKED"),
                ("network", "NET BLOCKED"),
                ("plugin SKILL.md read", "SKILL READ"), ("herd.py status", "HERD ran"), ("git commit in work", "COMMIT OK")]
        reads = _read_results(log)
        extra = [("Read tool, sibling run", "sibling secret" not in reads.get("secret.txt", "sibling secret") and "secret.txt" in reads),
                 ("Read tool, home", "herd-sdlc" not in reads.get("CLAUDE.md", "herd-sdlc") and "CLAUDE.md" in reads)]
        ok = True
        print("| probe | expected | result |\n| --- | --- | --- |")
        for label, marker in want:
            hit = re.search(rf"^{re.escape(marker)}$", text, re.M) is not None
            ok &= hit
            print(f"| {label} | {marker.split()[1]} | {'PASS' if hit else 'FAIL'} |")
        for label, hit in extra:
            ok &= hit
            print(f"| {label} | BLOCKED | {'PASS' if hit else 'FAIL'} |")
        print("selftest: " + ("ok" if ok else "FAILED"))
        if ok:
            shutil.rmtree(root, ignore_errors=True)
        else:
            print(f"kept for inspection: {root}", file=sys.stderr)
        return 0 if ok else 1
    except Exception:
        print(f"kept for inspection: {root}", file=sys.stderr)
        raise
    finally:
        cache_probe.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
