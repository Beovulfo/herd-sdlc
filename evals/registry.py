"""Eval discovery: one folder per eval under evals/, holding eval.py and fixture/. No list to edit.

A folder with neither is not an eval (results, testdata, __pycache__). A broken eval folder refuses the whole
registry with one message naming it.
"""
import importlib.util
import math
import re
from dataclasses import dataclass
from pathlib import Path

KINDS = ("replay", "scenario")
NAME = re.compile(r"[a-z0-9_]+")


class RegistryError(Exception):
    """An eval folder cannot be used. The message names the folder and the field or reason."""


@dataclass(frozen=True)
class Eval:
    name: str
    folder: Path
    kind: str
    description: str
    runs: int
    cost_usd: float  # per run
    score: object
    live_env: object = None  # optional live_env(env, tmp) -> env, run before a live launch
    any_run: bool = False  # ANY_RUN: the scorer holds for any Herd run, not only its fixture's (evals/stored.py)
    proposed: bool = False  # PROPOSED: scores behaviour Herd does not have yet; left out of suite runs and reports

    @property
    def fixture(self):
        return self.folder / "fixture"


def _import(path):
    spec = importlib.util.spec_from_file_location(f"herd_eval_{path.parent.name}", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:  # any failure to import is a broken eval
        raise RegistryError(f"{path} cannot be imported: {type(e).__name__}: {e}") from None
    return mod


def _check(mod, where):
    """The eval's fields as (kind, description, runs, cost_usd, score), or RegistryError on the first wrong one."""
    kind = getattr(mod, "KIND", None)
    if kind not in KINDS:
        raise RegistryError(f"{where}: KIND must be 'replay' or 'scenario', got {kind!r}")
    desc = getattr(mod, "DESCRIPTION", None)
    if not isinstance(desc, str) or not desc.strip():
        raise RegistryError(f"{where}: DESCRIPTION must be a non-empty string")
    runs = getattr(mod, "RUNS", None)
    if type(runs) is not int or runs < 1:
        raise RegistryError(f"{where}: RUNS must be a positive integer, got {runs!r}")
    cost = getattr(mod, "COST_USD", None)
    if not isinstance(cost, (int, float)) or isinstance(cost, bool) or not math.isfinite(cost) or cost < 0:
        raise RegistryError(f"{where}: COST_USD must be a finite number >= 0, got {cost!r}")
    score = getattr(mod, "score", None)
    if not callable(score):
        raise RegistryError(f"{where}: score must be a function score(run) -> (bool, str)")
    return kind, desc, runs, float(cost), score


def _flag(mod, folder, name):
    value = getattr(mod, name, False)
    if type(value) is not bool:
        raise RegistryError(f"{folder}/eval.py: {name} must be True or False, got {value!r}")
    return value


def load_evals(evals_dir):
    """{name: Eval} for every eval folder under evals_dir, in name order. RegistryError on a broken one."""
    base = Path(evals_dir)
    if not base.is_dir():
        raise RegistryError(f"{base} is not a folder")
    out = {}
    for folder in sorted(base.iterdir()):
        if not folder.is_dir():
            continue
        has_eval, has_fixture = (folder / "eval.py").is_file(), (folder / "fixture").is_dir()
        if not (has_eval or has_fixture):
            continue
        if not NAME.fullmatch(folder.name):
            raise RegistryError(f"{folder}: the folder name must match [a-z0-9_]+")
        if not has_eval:
            raise RegistryError(f"{folder} has a fixture/ but no eval.py")
        if not has_fixture:
            raise RegistryError(f"{folder} has no fixture/ folder")
        mod = _import(folder / "eval.py")
        kind, desc, runs, cost, score = _check(mod, f"{folder}/eval.py")
        live_env = getattr(mod, "live_env", None)
        if hasattr(mod, "live_env") and not callable(live_env):
            raise RegistryError(f"{folder}/eval.py: live_env must be a function live_env(env, tmp) -> env")
        out[folder.name] = Eval(folder.name, folder, kind, desc, runs, cost, score, live_env, _flag(mod, folder, "ANY_RUN"),
                               _flag(mod, folder, "PROPOSED"))
    if not out:
        raise RegistryError(f"{base} holds no eval folder (evals/<name>/eval.py with fixture/)")
    return out
