"""Step-by-step simulation of the delivery guy and the two KPIs.

Costs: a move costs step_seconds, a pick costs pick_seconds, the exit costs nothing.
distance_covered = number of moves. time_to_prepare_basket = elapsed time when the
delivery guy reaches the exit/checkout with every product picked.
"""


def iter_steps(problem, order, step_seconds=1.0, pick_seconds=2.0):
    """Yield one record per step: a move, a pick, or the exit. Times are running totals."""
    store = problem.store
    seq = [0] + list(order) + [problem.n + 1]
    distance = 0
    elapsed = 0.0
    step = 0

    def record(action, cell_index, product=None):
        row, col = divmod(cell_index, store.width)
        item = {
            "step": step,
            "action": action,
            "cell": [row, col],
        }
        if product is not None:
            item["product"] = product
        item["distance_covered"] = distance
        item["time_to_prepare_basket"] = elapsed
        return item

    for a, b in zip(seq, seq[1:]):
        for cell in problem.path(a, b):
            distance += 1
            elapsed += step_seconds
            step += 1
            yield record("move", cell)
        if 1 <= b <= problem.n:
            elapsed += pick_seconds
            step += 1
            yield record("pick", problem.points[b], problem.ids[b - 1])
    step += 1
    yield record("exit", problem.points[problem.n + 1])


def run(problem, order, step_seconds=1.0, pick_seconds=2.0):
    """Return (records, summary) for the whole route."""
    records = list(iter_steps(problem, order, step_seconds, pick_seconds))
    last = records[-1]
    summary = {
        "distance_covered": last["distance_covered"],
        "time_to_prepare_basket": last["time_to_prepare_basket"],
        "steps": len(records),
        "picks": problem.n,
        "order": [problem.ids[k - 1] for k in order],
    }
    return records, summary
