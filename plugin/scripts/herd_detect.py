"""Project-type detection for Herd: proposals only, nothing runs.

The per-ecosystem commands are conventions from general knowledge, not from docs.
The human confirms them (see skills/evidence).
"""
import json
import re
from pathlib import Path

NPM_STUB = "no test specified"


def npm_scripts(root):
    """package.json's `scripts` table, or {} when it is missing or broken."""
    try:
        scripts = json.loads((Path(root) / "package.json").read_text()).get("scripts", {})
    except (ValueError, AttributeError, OSError):
        return {}
    return scripts if isinstance(scripts, dict) else {}


def makefile(root):
    """The Makefile's text, or "" when there is none."""
    try:
        return (Path(root) / "Makefile").read_text()
    except (OSError, ValueError):
        return ""


def _node(root):
    test, lint = None, "npx eslint ."
    scripts = npm_scripts(root)
    if scripts:
        t = scripts.get("test")
        if isinstance(t, str) and t.strip() and NPM_STUB not in t:
            test = "npm test"
        if isinstance(scripts.get("lint"), str):
            lint = "npm run lint"
    return {"test": test, "lint": lint}


def _make(root):
    return {"test": "make test", "lint": None} if re.search(r"^test\s*:", makefile(root), re.M) else None


FIXED = [
    ("python", ("pyproject.toml", "setup.cfg", "requirements.txt"), {"test": "pytest", "lint": "ruff check ."}),
    ("rust", ("Cargo.toml",), {"test": "cargo test", "lint": "cargo clippy -- -D warnings"}),
    ("go", ("go.mod",), {"test": "go test ./...", "lint": "go vet ./..."}),
]
# Issue #332: a Python repository with a uv.lock file runs its tools through uv.
UV_PYTHON = {"test": "uv run pytest", "lint": "uv run ruff check ."}


def detect(root):
    """List of {type, markers, test, lint} for the supported ecosystems found in root."""
    root = Path(root)
    out = []
    for kind, markers, cmds in FIXED:
        found = [m for m in markers if (root / m).exists()]
        if found:
            if kind == "python" and (root / "uv.lock").is_file():
                cmds = UV_PYTHON
            out.append({"type": kind, "markers": found, **cmds})
    if (root / "package.json").exists():
        out.append({"type": "node", "markers": ["package.json"], **_node(root)})
    if (root / "Makefile").exists():
        cmds = _make(root)
        if cmds:
            out.append({"type": "make", "markers": ["Makefile"], **cmds})
    return out
