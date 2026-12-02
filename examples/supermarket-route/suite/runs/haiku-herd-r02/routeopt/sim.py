"""Step-by-step simulation of a picking route. One step is one move or one pick."""

from __future__ import annotations

from dataclasses import dataclass

STEP_SECONDS = 1
PICK_SECONDS = 5


@dataclass(frozen=True)
class Step:
    time: int  # seconds since the walk started
    row: int
    col: int
    distance: int  # steps walked so far
    picked: int  # products picked so far
    kind: str  # "move" or "pick"

    def line(self) -> str:
        return f"t={self.time} pos={self.row},{self.col} dist={self.distance} picked={self.picked}"


@dataclass(frozen=True)
class Run:
    order: tuple
    steps: tuple
    distance: int  # steps walked, start to checkout
    time: int  # time-to-prepare-basket, seconds
    picks: int


def _towards(grid, cur: int, row) -> int:
    """One step from cur along a shortest path to the target of row."""
    w, n = grid.w, grid.n
    want = row[cur] - 1
    col = cur % w
    options = []
    if cur >= w:
        options.append(cur - w)
    if cur + w < n:
        options.append(cur + w)
    if col:
        options.append(cur - 1)
    if col < w - 1:
        options.append(cur + 1)
    for nb in options:
        if row[nb] == want:
            return nb
    raise RuntimeError("no step towards the target")


def simulate(grid, start: int, end: int, stops) -> Run:
    steps: list[Step] = []
    cur = start
    clock = 0
    dist = 0
    picked = 0
    for pid, cell in list(stops) + [(None, end)]:
        row = grid.field(cell)
        while cur != cell:
            cur = _towards(grid, cur, row)
            clock += STEP_SECONDS
            dist += 1
            steps.append(Step(clock, *grid.rc(cur), dist, picked, "move"))
        if pid is not None:
            clock += PICK_SECONDS
            picked += 1
            steps.append(Step(clock, *grid.rc(cur), dist, picked, "pick"))
    return Run(tuple(pid for pid, _ in stops), tuple(steps), dist, clock, picked)
