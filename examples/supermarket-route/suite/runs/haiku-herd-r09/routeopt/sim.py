"""Step-by-step simulation of the picker's route, with live KPIs.

Each event is one cell moved ("move") or one product picked ("pick ID"),
and a final "done" event when the picker is back at the start.
Time = moves * cell_m / speed + picks * pick_time. Distance = moves * cell_m.
"""

from dataclasses import dataclass

from .planner import plan_routes

CELL_M = 1.0
SPEED_MPS = 1.0
PICK_TIME_S = 5.0


@dataclass(frozen=True)
class Event:
    step: int
    t: float          # seconds
    distance: float   # metres
    row: int
    col: int
    event: str        # "move", "pick ID" or "done"


@dataclass(frozen=True)
class Kpis:
    distance_m: float
    time_s: float
    picks: int
    moves: int


def simulate(planner, stops, speed=SPEED_MPS, pick_time=PICK_TIME_S, cell_m=CELL_M):
    """Generator of Events for one route (stops = start, picks..., start). Yields as it goes."""
    step = 0
    t = 0.0
    dist = 0.0
    start = stops[0].cell
    for k in range(1, len(stops)):
        src, dst = stops[k - 1], stops[k]
        for cell in planner.path(src.cell, dst.cell):
            step += 1
            t += cell_m / speed
            dist += cell_m
            r, c = planner.coords(cell)
            yield Event(step, t, dist, r, c, "move")
        if dst.pid is not None:
            step += 1
            t += pick_time
            r, c = planner.coords(dst.cell)
            yield Event(step, t, dist, r, c, f"pick {dst.pid}")
    r, c = planner.coords(start)
    yield Event(step, t, dist, r, c, "done")


def run_kpis(planner, stops, speed=SPEED_MPS, pick_time=PICK_TIME_S, cell_m=CELL_M):
    last = None
    moves = picks = 0
    for ev in simulate(planner, stops, speed, pick_time, cell_m):
        last = ev
        if ev.event == "move":
            moves += 1
        elif ev.event.startswith("pick"):
            picks += 1
    return Kpis(last.distance, last.t, picks, moves)


def format_event(ev):
    return f"step={ev.step} t={ev.t:.2f} distance={ev.distance:.1f} pos={ev.row},{ev.col} event={ev.event}"


def compare(store, products, speed=SPEED_MPS, pick_time=PICK_TIME_S):
    """Plan both routes and return (planner, listed_route, optimized_route, kpis_listed, kpis_optimized)."""
    planner, listed, optimized = plan_routes(store, products)
    kl = run_kpis(planner, listed, speed, pick_time)
    ko = run_kpis(planner, optimized, speed, pick_time)
    return planner, listed, optimized, kl, ko


def saving_fraction(kpis_listed, kpis_optimized):
    if kpis_listed.time_s <= 0:
        return 0.0
    return (kpis_listed.time_s - kpis_optimized.time_s) / kpis_listed.time_s
