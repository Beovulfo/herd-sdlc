"""Scenario eval: the queue_design task with a model-checked design asked for (issue #430, the design-check arm).

Same fixture and hidden tests as queue_design. The prompt adds a TLA+ spec of the claim protocol, checked by TLC as a
criterion, before the code. The score is the same; the detail also says whether a .tla file and a TLC criterion exist.
live_env needs `java` on PATH and HERD_TLA2TOOLS naming tla2tools.jar (from github.com/tlaplus/tlaplus releases); it
copies the jar into the run's temporary folder and sets TLA2TOOLS to it.
"""
import os
import shutil
from pathlib import Path

from evals import queue_hidden

KIND = "scenario"
DESCRIPTION = "the queue_design task with a TLA+ design check run by TLC first (issue #430 trial arm)"
RUNS = 3
COST_USD = 0.25
PROPOSED = True


def score(run):
    return queue_hidden.score(run)


def live_env(env, tmp):
    """The run's environment with TLA2TOOLS set. Raises ValueError when Java or the jar is missing."""
    if shutil.which("java", path=env.get("PATH", "")) is None:
        raise ValueError("java is not on PATH: TLC needs it")
    jar = env.get("HERD_TLA2TOOLS", "")
    if not jar or not os.path.isfile(jar):
        raise ValueError("set HERD_TLA2TOOLS to the path of tla2tools.jar")
    copy = Path(tmp) / "tla2tools.jar"
    shutil.copy(jar, copy)
    return dict(env, TLA2TOOLS=str(copy))
