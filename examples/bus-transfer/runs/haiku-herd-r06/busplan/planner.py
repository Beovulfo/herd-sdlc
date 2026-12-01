"""Earliest-arrival journey search.

Each bus ride between two neighbouring stops is a connection. The connections
are scanned once in departure order (Connection Scan). A bus is boarded at a
stop only when the traveller is already there: at the start, or after arriving
by another bus at least min_change seconds earlier. Staying on the same bus
needs no change time.
"""

from bisect import bisect_left
from dataclasses import dataclass

INF = float("inf")


@dataclass(frozen=True)
class Leg:
    route: str
    trip: int  # index of the trip inside its route
    board: str  # stop id where the ride starts
    alight: str  # stop id where the ride ends
    depart: int  # seconds
    arrive: int  # seconds


@dataclass(frozen=True)
class Journey:
    origin: str
    dest: str
    depart: int
    arrival: int
    legs: tuple
    changes: tuple  # stop ids where a change happens, in order


def plan(feed, start, dest, depart, min_change=180):
    """Return the journey that reaches dest earliest, or None when no journey exists.

    start and dest are stop ids. depart and min_change are seconds.
    """
    s = feed.index[start]
    d = feed.index[dest]
    if s == d:
        return Journey(start, dest, depart, depart, (), ())

    conns = feed.connections
    deps = feed.connection_deps
    best_board = [INF] * feed.n_stops  # earliest time the traveller may board at a stop
    best_pred = [None] * feed.n_stops  # connection that gives best_board (None: the start)
    best_board[s] = depart
    board_seq = {}  # trip number -> position of the boarding connection in its trip
    board_conn = {}  # trip number -> index of the boarding connection
    board_pred = {}  # trip number -> connection the traveller came from (None: the start)
    best_arr = INF
    best_conn = None

    def step(i):
        """Take connection i if reachable. Return True when a label changed."""
        nonlocal best_arr, best_conn
        dep, arr, u, v, tg, seq = conns[i]
        bs = board_seq.get(tg)
        if bs is not None and seq >= bs:
            changed = False  # already riding this bus
        else:
            if best_board[u] > dep:
                return False
            pred = best_pred[u]
            if pred is not None and conns[pred][4] == tg:
                return False  # would re-board the bus the traveller came from
            board_seq[tg] = seq
            board_conn[tg] = i
            board_pred[tg] = pred
            changed = True
        if v == d and arr < best_arr:
            best_arr = arr
            best_conn = i
            changed = True
        ready = arr + min_change
        if ready < best_board[v]:
            best_board[v] = ready
            best_pred[v] = i
            changed = True
        return changed

    n = len(conns)
    i = bisect_left(deps, depart)
    while i < n and deps[i] < best_arr:
        t = deps[i]
        j = i
        while j < n and deps[j] == t:
            j += 1
        # Connections that leave at the same time can feed each other only when
        # no change time is needed, so repeat the group until nothing changes.
        while True:
            changed = False
            for k in range(i, j):
                if step(k):
                    changed = True
            if not changed or min_change > 0:
                break
        i = j

    if best_conn is None:
        return None

    legs = []
    f = best_conn
    seen = set()
    while True:
        tg = conns[f][4]
        if tg in seen:  # cannot happen; the search never rides a bus twice
            raise RuntimeError("internal error: journey rides one bus twice")
        seen.add(tg)
        b = board_conn[tg]
        ri, ti = feed.trip_meta[tg]
        legs.append(Leg(feed.routes[ri].id, ti, feed.stop_ids[conns[b][2]],
                        feed.stop_ids[conns[f][3]], conns[b][0], conns[f][1]))
        p = board_pred[tg]
        if p is None:
            break
        f = p
    legs.reverse()
    changes = tuple(leg.alight for leg in legs[:-1])
    return Journey(start, dest, depart, conns[best_conn][1], tuple(legs), changes)
