"""Step-by-step simulation of a route with running KPIs.

One step = one cell move (1 s) or one pick (5 s). The KPIs are:
- distance: cells walked so far, including the walk back to the station;
- time: seconds so far. time-to-prepare-basket is the time at the last step.
"""
from collections import namedtuple

STEP_SECONDS = 1
PICK_SECONDS = 5

Step = namedtuple("Step", "index kind cell product_id distance time")


def simulate(units, step_seconds=STEP_SECONDS, pick_seconds=PICK_SECONDS):
    """Yield one Step per unit, with the running distance and time after it."""
    distance = 0
    time = 0
    for index, (kind, cell, product_id) in enumerate(units, 1):
        if kind == "move":
            distance += 1
            time += step_seconds
        else:
            time += pick_seconds
        yield Step(index, kind, cell, product_id, distance, time)
