"""Step-by-step simulation of the optimized route and the KPI summary."""
from .store import parse_map, parse_list, Dist
from .plan import plan_optimized, plan_baseline, PICK_SECONDS


def simulate(map_text, list_text):
    """Return (step_lines, summary_lines) for the optimized route.

    Step lines: `step N t=Ts d=D at=(x,y) move` or `... pick ID NAME`.
    Summary lines: optimized, baseline (list order) and saving.
    """
    store = parse_map(map_text)
    ids = parse_list(list_text, store)
    D = Dist(store)
    route = plan_optimized(store, ids, D)
    base = plan_baseline(store, ids, D)

    steps = []
    t = 0
    d = 0
    n = 0
    cur = store.start

    def at(cell):
        x, y = store.xy(cell)
        return f"at=({x},{y})"

    for pid, cell in route.stops:
        for c in D.path(cur, cell)[1:]:
            d += 1
            t += 1
            n += 1
            steps.append(f"step {n} t={t}s d={d} {at(c)} move")
        cur = cell
        t += PICK_SECONDS
        n += 1
        p = store.products[pid]
        steps.append(f"step {n} t={t}s d={d} {at(cur)} pick {pid} {p.name}")
    for c in D.path(cur, store.end)[1:]:
        d += 1
        t += 1
        n += 1
        steps.append(f"step {n} t={t}s d={d} {at(c)} move")

    base_time = base.distance + PICK_SECONDS * len(ids)
    saving = 100.0 * (base_time - t) / base_time
    summary = [
        f"optimized: time={t}s distance={d}",
        f"baseline: time={base_time}s distance={base.distance}",
        f"saving: {saving:.1f}%",
    ]
    return steps, summary
