"""Solve one store file and one customer list."""

from __future__ import annotations

from dataclasses import dataclass

from .grid import Grid
from .model import RouteError, parse_store
from .plan import Item, fixed_order, optimize
from .sim import Run, simulate


@dataclass(frozen=True)
class Solution:
    order: tuple  # optimized visiting order (product ids)
    optimized: Run
    baseline: Run  # the customer's list order, same pick cells rules

    @property
    def time_saving(self) -> float:
        base = self.baseline.time
        return 0.0 if base == 0 else 100.0 * (base - self.optimized.time) / base

    @property
    def distance_saving(self) -> float:
        base = self.baseline.distance
        return 0.0 if base == 0 else 100.0 * (base - self.optimized.distance) / base


def _requested(grid: Grid, store, items, start: int) -> list[Item]:
    from_start = grid.field(start)
    out = []
    for listed in items:
        product = store.products[listed.pid]
        cells = grid.candidates(product.row, product.col)
        if not cells:
            raise RouteError(
                f"product {product.pid} ({product.name}) has no floor cell beside it to pick from"
            )
        reach = tuple(c for c in cells if from_start[c] >= 0)
        if not reach:
            raise RouteError(f"product {product.pid} ({product.name}) cannot be reached from S")
        out.append(Item(product.pid, reach))
    return out


def solve(map_text: str, list_text: str | None = None) -> Solution:
    store, items = parse_store(map_text, list_text)
    grid = Grid(store.rows)
    start = grid.index(*store.start)
    end = grid.index(*store.end)
    if grid.field(start)[end] < 0:
        raise RouteError("checkout E cannot be reached from S")
    requested = _requested(grid, store, items, start)
    best = optimize(grid, start, end, requested)
    listed = fixed_order(grid, start, end, requested)
    optimized = simulate(grid, start, end, best)
    baseline = simulate(grid, start, end, listed)
    return Solution(optimized.order, optimized, baseline)
