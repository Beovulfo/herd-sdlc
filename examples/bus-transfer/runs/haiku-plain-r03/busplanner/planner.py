"""Earliest-arrival journey search (Connection Scan Algorithm).

Rules
- You start at an origin stop at the departure time and may board any bus that
  leaves at or after it.
- To change from one bus to another you need at least `min_change` seconds
  between arriving at the stop and the next bus leaving it.  Staying on the
  same bus needs no change time.
- You may walk between stops listed in transfers.txt.  A walk is treated like
  any other arrival: after it you still need `min_change` before boarding.
  Walking through intermediate stops is included: the loader precomputes the
  shortest walk between every pair of stops (see gtfs._walk_closure), so the
  planner walks once from each bus arrival.

The search scans connections in departure order and stops as soon as no later
connection can improve the best arrival at a destination.  Each stop keeps one
label: the earliest arrival.  That single label is enough because the change
time is the same for every arrival, so the earliest arrival is always the
earliest moment you can board.
"""

from __future__ import annotations

import heapq
from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Optional

from .gtfs import DAY, Timetable, format_time

NO_TIME = 1 << 62


class _Board:
    """A boarding of one trip run: where and when, and how we got to that stop."""

    __slots__ = ("prev", "inst", "stop", "time", "seq")

    def __init__(self, prev, inst, stop, time, seq):
        self.prev = prev        # label at the boarding stop
        self.inst = inst        # trip-run number
        self.stop = stop        # boarding stop number
        self.time = time        # departure time
        self.seq = seq          # stop position of the boarding within the trip run


class _Label:
    """Earliest known arrival at a stop."""

    __slots__ = ("stop", "time", "ready", "board", "alight_seq", "walk_from", "walk_secs")

    def __init__(self, stop, time, ready, board=None, alight_seq=0, walk_from=None, walk_secs=0):
        self.stop = stop
        self.time = time            # arrival time
        self.ready = ready          # earliest departure you can catch from here
        self.board = board          # set when the arrival is by bus
        self.alight_seq = alight_seq
        self.walk_from = walk_from  # set when the arrival is by walking
        self.walk_secs = walk_secs


@dataclass(frozen=True)
class Ride:
    trip_id: str
    route: str
    board_stop: int         # stop number (see Timetable.stop_names)
    depart: int
    alight_stop: int
    arrive: int
    hops: int               # number of stop-to-stop segments on this bus


@dataclass(frozen=True)
class Walk:
    from_stop: int
    to_stop: int
    depart: int
    arrive: int


@dataclass(frozen=True)
class Journey:
    depart: int             # the time the traveller asked to leave
    arrive: int
    legs: tuple             # Ride and Walk objects, in travel order

    @property
    def rides(self) -> list:
        return [leg for leg in self.legs if isinstance(leg, Ride)]

    @property
    def changes(self) -> int:
        return max(0, len(self.rides) - 1)

    @property
    def first_departure(self) -> int:
        return self.legs[0].depart if self.legs else self.depart


def plan(tt: Timetable, origins: Iterable[int], destinations: Iterable[int],
         depart: int, day: date, min_change: int = 180,
         horizon: int = DAY) -> Optional[Journey]:
    """Earliest-arrival journey from any origin to any destination.

    depart   seconds after midnight of `day` (may exceed 86400)
    day      the service date the departure refers to
    min_change  seconds needed between getting off one bus and getting on the next
    horizon  how far after `depart` a bus may leave and still be used
    Returns None when no journey exists within the horizon.
    """
    if min_change < 1:
        # Zero change time creates ties that a one-pass scan cannot order safely.
        raise ValueError("min_change must be at least 1 second")
    origins = set(origins)
    dests = set(destinations)
    if not origins or not dests:
        return None
    if origins & dests:
        return Journey(depart, depart, ())

    n = tt.n_stops
    best = [None] * n
    is_dest = [False] * n
    for d in dests:
        is_dest[d] = True
    foot = tt.footpaths
    dest_label: Optional[_Label] = None
    dest_time = NO_TIME

    def offer(lab: _Label) -> None:
        """Store an arrival that improves its stop, and track the best destination."""
        nonlocal dest_label, dest_time
        cur = best[lab.stop]
        if cur is not None and cur.time <= lab.time:
            return
        best[lab.stop] = lab
        if is_dest[lab.stop] and lab.time < dest_time:
            dest_time = lab.time
            dest_label = lab

    def relax_walks(lab: _Label) -> None:
        for other, secs in foot[lab.stop]:
            t = lab.time + secs
            cur = best[other]
            if cur is None or t < cur.time:
                offer(_Label(other, t, t + min_change, None, 0, lab, secs))

    # Starting point: no change time applies before the first bus.
    for o in origins:
        start = _Label(o, depart, depart)
        best[o] = start
    for o in origins:
        relax_walks(best[o])

    dep, arr = tt.dep, tt.arr
    dep_stop, arr_stop = tt.dep_stop, tt.arr_stop
    trip, seq, svc = tt.trip, tt.seq, tt.svc
    limit = depart + horizon
    n_conn = len(dep)

    # Service flags for the day before, the day itself and the day after.
    flags = {k: tt.active_flags(day + timedelta(days=k)) for k in (-1, 0, 1)}

    def stream(k: int):
        """Connections of services running on day+k, as absolute departure times."""
        offset = k * DAY
        i0 = bisect_left(dep, depart - offset)
        active = flags[k]
        for idx in range(i0, n_conn):
            if active[svc[idx]]:
                yield (dep[idx] + offset, idx, k)

    trip_end = tt.trip_end
    reached = {}            # (trip run, day offset) -> _Board
    riding_until = -NO_TIME  # latest time any boarded bus is still running
    for t_dep, idx, k in heapq.merge(stream(-1), stream(0), stream(1)):
        # The horizon limits when you may board.  A bus already boarded may
        # run on past it, so keep scanning while such a bus is still running.
        if t_dep >= dest_time or (t_dep > limit and t_dep > riding_until):
            break
        inst = trip[idx]
        s = seq[idx]
        key = inst * 3 + k + 1
        rec = reached.get(key)
        if rec is None:
            if t_dep > limit:
                continue
            ds = dep_stop[idx]
            lab = best[ds]
            if lab is None or lab.ready > t_dep:
                continue
            rec = _Board(lab, inst, ds, t_dep, s)
            reached[key] = rec
            riding_until = max(riding_until, trip_end[inst] + k * DAY)
        elif s <= rec.seq:
            continue        # before our boarding point on this run
        a_t = arr[idx] + k * DAY
        a_s = arr_stop[idx]
        cur = best[a_s]
        if cur is not None and cur.time <= a_t:
            continue
        lab = _Label(a_s, a_t, a_t + min_change, rec, s + 1)
        offer(lab)
        relax_walks(lab)

    if dest_label is None:
        return None

    legs = []
    lab = dest_label
    while True:
        if lab.board is not None:
            rec = lab.board
            legs.append(Ride(
                trip_id=tt.trip_ids[rec.inst],
                route=tt.trip_routes[rec.inst],
                board_stop=rec.stop,
                depart=rec.time,
                alight_stop=lab.stop,
                arrive=lab.time,
                hops=lab.alight_seq - rec.seq,
            ))
            lab = rec.prev
        elif lab.walk_from is not None:
            prev = lab.walk_from
            legs.append(Walk(prev.stop, lab.stop, prev.time, lab.time))
            lab = prev
        else:
            break
    legs.reverse()
    return Journey(depart, dest_label.time, tuple(legs))


def explain_no_journey(tt: Timetable, origins: Iterable[int], destinations: Iterable[int],
                       depart: int, day: date, min_change: int = 180,
                       horizon: int = DAY) -> str:
    """Say why plan() found nothing, in terms a traveller can act on."""
    origins = set(origins)
    clock = _clock(depart)
    window_end = depart + horizon

    # 1. Is there any bus leaving an origin within the horizon?
    if not _any_departure(tt, origins, depart, day, window_end):
        return (f"No bus leaves the departure stop after {clock} within "
                f"{horizon // 3600} h on {day.isoformat()}.")

    # 2. Is the destination reachable at all on this day?
    first = plan(tt, origins, destinations, 0, day, min_change, horizon=2 * DAY)
    if first is None:
        return (f"No bus connection links these stops on {day.isoformat()} "
                f"(or the following day). Check the stop names and the calendar.")
    return (f"Buses do link these stops on {day.isoformat()}, but none can get you there "
            f"after {clock} with at least {min_change // 60} min between buses. "
            f"The earliest journey of the day leaves at {_clock(first.first_departure)} "
            f"and arrives at {_clock(first.arrive)}; try an earlier departure.")


def _any_departure(tt: Timetable, origins: set, depart: int, day: date, window_end: int) -> bool:
    for k in (-1, 0, 1):
        offset = k * DAY
        active = tt.active_flags(day + timedelta(days=k))
        for idx in range(bisect_left(tt.dep, depart - offset), len(tt.dep)):
            t = tt.dep[idx] + offset
            if t > window_end:
                break
            if tt.dep_stop[idx] in origins and active[tt.svc[idx]]:
                return True
    return False


def _clock(seconds: int) -> str:
    return format_time(seconds)
