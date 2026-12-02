"""Turning a visiting order into a step-by-step trace and its KPIs.

A step is one move to a neighbouring walkable cell, or one product pick. Running time and running
distance are printed on every step; the last step holds the totals."""
from dataclasses import dataclass

from routeopt.plan import best_route, route_for_order


@dataclass(frozen=True)
class Step:
    n: int
    kind: str  # "move" or "pick"
    cell: tuple  # (row, col)
    time: int
    distance: int
    product: object = None  # Stop for picks


def trace_route(plan, order, cells, step_seconds=1, pick_seconds=5):
    grid = plan.grid
    steps = []
    time_ = distance = 0
    here = plan.start
    legs = [(cell, plan.stops[k]) for k, cell in zip(order, cells)] + [(plan.start, None)]
    for target, stop in legs:
        walk = grid.path(here, target)
        if walk is None:
            raise RuntimeError("internal error: no walk between two cells the planner reached")
        for cell in walk[1:]:
            distance += 1
            time_ += step_seconds
            steps.append(Step(len(steps) + 1, "move", grid.cell(cell), time_, distance))
        here = target
        if stop is not None:
            time_ += pick_seconds
            steps.append(Step(len(steps) + 1, "pick", grid.cell(target), time_, distance, stop))
    return steps


def strategies(plan, step_seconds=1, pick_seconds=5):
    """Returns {'optimized': steps, 'list-order': steps} for the same plan."""
    order, cells = best_route(plan)
    _, list_cells = route_for_order(plan, list(range(len(plan.stops))))
    return {
        "optimized": trace_route(plan, order, cells, step_seconds, pick_seconds),
        "list-order": trace_route(plan, list(range(len(plan.stops))), list_cells, step_seconds, pick_seconds),
    }
