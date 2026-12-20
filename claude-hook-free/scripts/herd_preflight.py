"""Read-only checks of the customer's externally provisioned development environment."""
import json
import os
import re
import shutil
import sys
import tomllib
from pathlib import Path, PureWindowsPath

import herd_detect

MARKERS = (
    ".devcontainer/devcontainer.json", ".devcontainer.json", "Dockerfile",
    "compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml",
    ".github/workflows", "uv.lock", "poetry.lock", "package-lock.json",
    "pnpm-lock.yaml", "yarn.lock", "Cargo.lock", "go.sum",
)
KEYS = {"validation", "required_tools", "required_paths", "build", "typecheck"}


def _tool_name(name):
    return re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+\-]*", name) is not None


def _relative_path(name):
    path = Path(name)
    windows = PureWindowsPath(name)
    return (bool(name.strip()) and not any(ord(c) < 32 for c in name)
            and not path.is_absolute() and not windows.drive and not windows.root
            and ".." not in path.parts and ".." not in windows.parts
            and path != Path("."))


def _list(cfg, key, valid):
    values = cfg.get(key, [])
    if not isinstance(values, list) or not all(isinstance(v, str) and valid(v) for v in values):
        raise ValueError(f"herd.toml: [environment] {key} must be a list of "
                         + ("executable names" if key == "required_tools" else "relative project paths"))
    if len(set(values)) != len(values):
        raise ValueError(f"herd.toml: [environment] {key} contains a duplicate")
    return values


def _config(root):
    path = root / "herd.toml"
    try:
        config = tomllib.loads(path.read_text()) if path.exists() else {}
    except (OSError, ValueError) as e:
        raise ValueError(f"herd.toml: unreadable ({e})") from None
    if "environment" not in config:
        return config, None
    cfg = config["environment"]
    if not isinstance(cfg, dict):
        raise ValueError("herd.toml: environment must be a table")
    if unknown := cfg.keys() - KEYS:
        raise ValueError("herd.toml: unknown [environment] key: " + ", ".join(sorted(unknown)))
    if cfg.get("validation", "strict") not in ("strict", "warn"):
        raise ValueError('herd.toml: [environment] validation must be "strict" or "warn"')
    for key in ("build", "typecheck"):
        if key in cfg and (not isinstance(cfg[key], str) or not cfg[key].strip()):
            raise ValueError(f"herd.toml: [environment] {key} must be a non-blank command string")
    return config, cfg


def declared(root):
    """Issue #428: {"typecheck": cmd, "build": cmd}, the ones herd.toml [environment] declares; {} when none, or when
    herd.toml is unreadable (preflight reports that)."""
    try:
        _, cfg = _config(Path(root))
    except ValueError:
        return {}
    return {k: cfg[k] for k in ("typecheck", "build") if cfg and k in cfg}


def _present(root, name):
    try:
        return (root / name).exists()
    except OSError:
        return False


def _missing_tools(root, tools):
    # Resolve relative PATH entries in the task's checkout, not the caller's (a new worktree can differ).
    search_path = os.pathsep.join(str(root / part) for part in os.get_exec_path())
    return [name for name in tools if not shutil.which(name, path=search_path)]


def _requirements(root, cfg):
    tools = _list(cfg, "required_tools", _tool_name)
    paths = _list(cfg, "required_paths", _relative_path)
    missing_tools = _missing_tools(root, tools)
    missing_paths = [name for name in paths if not _present(root, name)]
    status = "requirements-present" if tools or paths else "unconfigured"
    if missing_tools or missing_paths:
        status = "warning" if cfg.get("validation") == "warn" else "blocked"
    return {"status": status, "required_tools": tools, "required_paths": paths,
            "missing_tools": missing_tools, "missing_paths": missing_paths}


def _build_commands(root):
    """Only propose build/typecheck targets that the project actually declares."""
    scripts, make = herd_detect.npm_scripts(root), herd_detect.makefile(root)
    commands = {"build": [], "typecheck": []}
    for key in commands:
        if isinstance(scripts.get(key), str) and scripts[key].strip():
            commands[key].append(f"npm run {key}")
        if re.search(rf"^{key}\s*:", make, re.M):
            commands[key].append(f"make {key}")
    return commands


def _commands(config, projects, builds):
    commands = {key: [] for key in ("test", "lint")} | builds
    for project in projects:
        for key in ("test", "lint"):
            if project[key] and project[key] not in commands[key]:
                commands[key].append(project[key])
    for key in ("build", "typecheck"):
        if key in config.get("environment", {}):
            commands[key] = [config["environment"][key]]
    for key in ("test", "lint"):
        table = config.get(key, {})
        if isinstance(table, dict) and isinstance(table.get("command"), str) and table["command"].strip():
            commands[key] = [table["command"]]
    return commands


def inspect(root):
    """Report declarations and proposals, never execute a command or provision a dependency."""
    root = Path(root)
    config, cfg = _config(root)
    report = _requirements(root, cfg or {})
    projects = herd_detect.detect(root)
    builds = _build_commands(root)
    # Candidates from Herd's own conventions, not arbitrary shell commands from customer config.
    suggested_tools = sorted({project[key].split()[0] for project in projects
                              for key in ("test", "lint") if project[key]}
                             | {command.split()[0] for commands in builds.values()
                                for command in commands})
    return report | {"suggested_tools": suggested_tools,
                     "missing_suggested_tools": _missing_tools(root, suggested_tools),
                     "markers": [name for name in MARKERS if (root / name).exists()],
                     "projects": projects, "commands": _commands(config, projects, builds)}


def _message(report):
    missing = (["tool " + name for name in report["missing_tools"]]
               + ["path " + name for name in report["missing_paths"]])
    return ("environment preflight: missing " + ", ".join(missing)
            + "; provision the customer's execution environment, then retry")


def require(root):
    """Enforce declared requirements at intake, in the actual task checkout."""
    root = Path(root)
    _, cfg = _config(root)
    if cfg is not None:
        report = _requirements(root, cfg)
        if report["status"] == "blocked":
            raise ValueError(_message(report))
        if report["status"] == "warning":
            print("warning: " + _message(report), file=sys.stderr)


def command(root):
    report = inspect(root)
    print(json.dumps(report, indent=2))
    if report["status"] in ("blocked", "warning"):
        print(_message(report), file=sys.stderr)
    return int(report["status"] == "blocked")
