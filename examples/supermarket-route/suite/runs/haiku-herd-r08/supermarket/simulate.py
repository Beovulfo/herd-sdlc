"""Step-by-step simulation of the picker: every move and every pick is one event.

Time model: a move costs weight / walk_speed (1 cell = 1 unit by default); a pick costs
pick_seconds. The basket is ready when the picker reaches E (S when there is no E),
after the last pick.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    kind: str  # "move" or "pick"
    where: str  # node label the picker is at after this event
    product: object  # the product picked (pick events only)
    distance: float  # running distance-covered
    time: float  # running time-to-prepare-basket


def simulate(net, router, order, spots, walk_speed=1.0, pick_seconds=5.0):
    """Return (events, total distance, total time)."""
    events = []
    state = {"distance": 0.0, "time": 0.0}

    def walk(src, dst):
        for node, weight in router.path(src, dst):
            state["distance"] += weight
            state["time"] += weight / walk_speed
            events.append(Event("move", net.label(node), None, state["distance"], state["time"]))

    here = net.start
    for stop, spot in zip(order, spots):
        walk(here, spot)
        here = spot
        state["time"] += pick_seconds
        events.append(Event("pick", net.label(spot), stop.product, state["distance"], state["time"]))
    walk(here, net.end if net.end is not None else net.start)
    return events, state["distance"], state["time"]
