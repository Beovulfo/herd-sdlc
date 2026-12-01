"""Earliest arrival over bus timetables, with a minimum change time between buses.

Method: Dijkstra over "ready at stop" events. Being ready at a stop at time R means
you may board any bus there departing at or after R. Boarding a bus at position j makes
every later position of that bus reachable. Alighting at stop s at time a makes you ready
at s at time a + MIN_CHANGE. A stop is expanded once, at its earliest ready time.
The first arrival at the destination to leave the queue is the earliest arrival.
"""

import heapq
import itertools
from bisect import bisect_left
from dataclasses import dataclass, field

from .feed import fmt_clock

MIN_CHANGE = 180  # seconds: the least time to get from one bus to another at the same stop


class NoJourney(Exception):
    """No journey exists for the query. This is an answer, not bad input."""


@dataclass
class Leg:
    trip_id: str
    route_id: str
    board_stop: str
    board_time: int
    alight_stop: str
    alight_time: int


@dataclass
class Journey:
    arrive: int
    legs: list = field(default_factory=list)


class Planner:
    """Timetable index for one service date. Build once, query many times."""

    def __init__(self, feed, date=None):
        self.trips = [t for t in feed.trips if feed.runs_on(t.service_id, date)]
        self.stop_index = {}
        self.stop_ids = []
        self.S, self.A, self.D = [], [], []
        boarding = {}
        for ti, tr in enumerate(self.trips):
            st = []
            for sid in tr.stops:
                i = self.stop_index.get(sid)
                if i is None:
                    i = self.stop_index[sid] = len(self.stop_ids)
                    self.stop_ids.append(sid)
                st.append(i)
            self.S.append(st)
            self.A.append(tr.arr)
            self.D.append(tr.dep)
            for j, i in enumerate(st):
                boarding.setdefault(i, []).append((tr.dep[j], ti, j))
        self.board_entries = [None] * len(self.stop_ids)
        self.board_deps = [None] * len(self.stop_ids)
        for i, entries in boarding.items():
            entries.sort()
            self.board_entries[i] = entries
            self.board_deps[i] = [e[0] for e in entries]

    def query(self, from_id, to_id, depart):
        """Earliest arrival from stop from_id to stop to_id, leaving at `depart` (seconds)."""
        if from_id == to_id:
            return Journey(arrive=depart)
        src = self.stop_index.get(from_id)
        dst = self.stop_index.get(to_id)
        if src is None or dst is None:
            raise NoJourney()
        S, A = self.S, self.A
        seq = itertools.count()
        done = bytearray(len(self.stop_ids))
        board = {}  # trip index -> (boarding position, ready event that allowed it)
        # heap entries: (time, tie-breaker, kind, x, y); kind 0 = ready(stop x, source y),
        # kind 1 = arrival(trip x, position y)
        heap = [(depart, next(seq), 0, src, None)]
        while heap:
            time, _, kind, x, y = heapq.heappop(heap)
            if kind == 1:
                return self._journey(board, x, y)
            if done[x]:
                continue
            done[x] = 1
            deps = self.board_deps[x]
            if deps is None:
                continue
            entries = self.board_entries[x]
            for i in range(bisect_left(deps, time), len(deps)):
                _, t, j = entries[i]
                cur = board.get(t)
                if cur is not None and cur[0] <= j:
                    continue
                st, at = S[t], A[t]
                # Alight only after the boarding position. When the bus was already boarded
                # later, also cover the positions up to and including that later boarding.
                hi = len(st) if cur is None else cur[0] + 1
                for k in range(j + 1, hi):
                    if st[k] == dst:
                        heapq.heappush(heap, (at[k], next(seq), 1, t, k))
                    heapq.heappush(heap, (at[k] + MIN_CHANGE, next(seq), 0, st[k], (t, k)))
                board[t] = (j, y)
        raise NoJourney()

    def _journey(self, board, t, k):
        chain = []
        while True:
            j, source = board[t]
            chain.append((t, j, k))
            if source is None:
                break
            t, k = source
        chain.reverse()
        legs = []
        for t, j, k in chain:
            tr = self.trips[t]
            legs.append(
                Leg(
                    tr.trip_id,
                    tr.route_id,
                    self.stop_ids[self.S[t][j]],
                    self.D[t][j],
                    self.stop_ids[self.S[t][k]],
                    self.A[t][k],
                )
            )
        return Journey(arrive=legs[-1].alight_time, legs=legs)


def render(journey):
    """The output contract: ARRIVE, then LEG and CHANGE lines in travel order."""
    lines = [f"ARRIVE {fmt_clock(journey.arrive)}"]
    for i, leg in enumerate(journey.legs):
        if i:
            prev = journey.legs[i - 1]
            lines.append(
                f"CHANGE stop={prev.alight_stop} arrive={fmt_clock(prev.alight_time)}"
                f" depart={fmt_clock(leg.board_time)}"
            )
        lines.append(
            f"LEG route={leg.route_id} trip={leg.trip_id}"
            f" board={leg.board_stop}@{fmt_clock(leg.board_time)}"
            f" alight={leg.alight_stop}@{fmt_clock(leg.alight_time)}"
        )
    return "\n".join(lines) + "\n"
