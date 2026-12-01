"""Load a GTFS feed into a flat, index-based timetable.

Required files: stops.txt, trips.txt, stop_times.txt (routes.txt is used for
names when present).  Optional: calendar.txt, calendar_dates.txt,
frequencies.txt, transfers.txt.

Every trip run becomes a list of *connections* (one bus hop between two
consecutive stops).  Connections are sorted by departure time, which is what
the planner scans.  Times are seconds after midnight of the service day; hours
may exceed 23 (GTFS allows 25:10 for trips running past midnight).
"""

from __future__ import annotations

import csv
import datetime as dt
import heapq
import os
from array import array
from collections import defaultdict
from dataclasses import dataclass, field

DAY = 86400
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class FeedError(ValueError):
    """The feed is missing something essential."""


def parse_clock(text: str) -> int:
    """'HH:MM' or 'HH:MM:SS' -> seconds after midnight (hours may exceed 23)."""
    parts = text.strip().split(":")
    if len(parts) == 2:
        parts.append("0")
    if len(parts) != 3:
        raise ValueError(f"bad time {text!r}, expected HH:MM[:SS]")
    h, m, s = (int(p) for p in parts)
    if m < 0 or m > 59 or s < 0 or s > 59 or h < 0:
        raise ValueError(f"bad time {text!r}")
    return h * 3600 + m * 60 + s


def format_time(seconds: int) -> str:
    """Seconds after service-day midnight -> 'HH:MM', with '(+1)' past midnight."""
    days, rem = divmod(seconds, DAY)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    return f"{h:02d}:{m:02d}" + (f" (+{days})" if days else "")


def _rows(folder: str, name: str, required: bool = False):
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        if required:
            raise FeedError(f"{name} is missing from the feed folder {folder!r}")
        return iter(())
    fh = open(path, newline="", encoding="utf-8-sig")
    reader = csv.DictReader(fh)
    # Strip header names once; values are stripped by _field when used.
    if reader.fieldnames:
        reader.fieldnames = [f.strip() for f in reader.fieldnames]
    return _closing(fh, reader)


def _closing(fh, reader):
    try:
        yield from reader
    finally:
        fh.close()


def _field(row: dict, key: str) -> str:
    value = row.get(key)
    return value.strip() if value else ""


MAX_WALK_SECONDS = 900   # longest walk the planner will chain through several stops


def _walk_closure(direct: list, max_walk: int = MAX_WALK_SECONDS) -> list:
    """Shortest walk from each stop to the stops it can reach on foot.

    The planner relaxes walks once, from a bus arrival or the start.  Walking
    through intermediate stops must therefore already be included, which is
    what the closure provides.  Explicit transfers from transfers.txt are always
    kept.  Walks that chain several transfers stop at `max_walk` seconds, so
    the closure stays local even when transfers connect the whole city.
    Returns, per stop, [(stop, seconds)] sorted by time.
    """
    closure = []
    for src in range(len(direct)):
        if not direct[src]:
            closure.append([])
            continue
        dist = {}
        heap = []
        for v, w in direct[src].items():    # explicit transfers, no cutoff
            dist[v] = w
            heap.append((w, v))
        heapq.heapify(heap)
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist.get(u, d) or u == src:
                continue
            for v, w in direct[u].items():
                nd = d + w
                if nd > max_walk or v == src:
                    continue
                if v not in dist or nd < dist[v]:
                    dist[v] = nd
                    heapq.heappush(heap, (nd, v))
        dist.pop(src, None)
        reach = sorted(dist.items(), key=lambda vd: vd[1])
        closure.append(reach)
    return closure


def _fill_times(arrs: list, deps: list) -> bool:
    """Complete GTFS stop times in place.

    A missing arrival or departure is copied from the other one.  Stops with
    no time at all are interpolated between the nearest timed stops.  Returns
    False when the trip cannot be completed (e.g. no times at the ends).
    """
    n = len(arrs)
    for i in range(n):
        if arrs[i] is None and deps[i] is None:
            continue
        if arrs[i] is None:
            arrs[i] = deps[i]
        if deps[i] is None:
            deps[i] = arrs[i]
    # Index of the next timed stop at or after each position.
    nxt = [None] * n
    q = None
    for i in range(n - 1, -1, -1):
        if arrs[i] is not None:
            q = i
        nxt[i] = q
    p = None
    for i in range(n):
        if arrs[i] is not None:
            p = i
            continue
        if p is None or nxt[i] is None:
            return False
        q = nxt[i]
        t = arrs[p] + (arrs[q] - arrs[p]) * (i - p) // (q - p)
        arrs[i] = deps[i] = t
    return True


@dataclass
class Timetable:
    stop_ids: list
    stop_names: list
    stop_index: dict
    trip_ids: list                  # per trip run (frequency copies get a suffix)
    trip_routes: list               # per trip run: route label for display
    trip_end: list                  # per trip run: arrival time at its last stop
    service_index: dict             # service_id -> service number
    calendar: list                  # per service: (start_ord, end_ord, weekday flags) or None
    exceptions: dict                # date ordinal -> [(service number, 1 add | 2 remove)]
    # Connections, sorted by departure time (seconds after service-day midnight).
    dep: array
    arr: array
    dep_stop: array
    arr_stop: array
    trip: array                     # trip-run number of each connection
    seq: array                      # stop position of the departure within its trip run
    svc: array                      # service number of each connection
    footpaths: list                 # per stop: [(other stop, walk seconds)]
    warnings: list = field(default_factory=list)

    @property
    def n_stops(self) -> int:
        return len(self.stop_ids)

    @property
    def n_connections(self) -> int:
        return len(self.dep)

    def active_flags(self, day: dt.date) -> list:
        """For each service number: does it run on this calendar date?"""
        ordinal = day.toordinal()
        wd = day.weekday()
        flags = [False] * len(self.calendar)
        for i, cal in enumerate(self.calendar):
            if cal is not None:
                start, end, days = cal
                flags[i] = start <= ordinal <= end and days[wd]
        for svc, kind in self.exceptions.get(ordinal, ()):
            flags[svc] = kind == 1
        return flags


def load_feed(folder: str, max_walk: int = MAX_WALK_SECONDS) -> Timetable:
    """Read a GTFS feed folder.  max_walk caps chained walks (see _walk_closure)."""
    warnings: list = []

    # Stops -----------------------------------------------------------------
    stop_ids, stop_names, stop_index = [], [], {}
    for row in _rows(folder, "stops.txt", required=True):
        sid = _field(row, "stop_id")
        if not sid:
            continue
        if sid in stop_index:
            warnings.append(f"duplicate stop_id {sid!r} ignored")
            continue
        stop_index[sid] = len(stop_ids)
        stop_ids.append(sid)
        stop_names.append(_field(row, "stop_name") or sid)

    # Routes ----------------------------------------------------------------
    route_label = {}
    for row in _rows(folder, "routes.txt"):
        rid = _field(row, "route_id")
        route_label[rid] = (_field(row, "route_short_name")
                            or _field(row, "route_long_name") or rid)

    # Services and trips ----------------------------------------------------
    service_index: dict = {}

    def svc_no(service_id: str) -> int:
        if service_id not in service_index:
            service_index[service_id] = len(service_index)
        return service_index[service_id]

    trip_info = {}          # trip_id -> (route label, service number)
    trip_order = []
    for row in _rows(folder, "trips.txt", required=True):
        tid = _field(row, "trip_id")
        if not tid or tid in trip_info:
            continue
        rid = _field(row, "route_id")
        trip_info[tid] = (route_label.get(rid, rid), svc_no(_field(row, "service_id")))
        trip_order.append(tid)

    calendar_raw = {}
    for row in _rows(folder, "calendar.txt"):
        svc = svc_no(_field(row, "service_id"))
        days = tuple(_field(row, w) == "1" for w in WEEKDAYS)
        start = dt.datetime.strptime(_field(row, "start_date"), "%Y%m%d").date()
        end = dt.datetime.strptime(_field(row, "end_date"), "%Y%m%d").date()
        calendar_raw[svc] = (start.toordinal(), end.toordinal(), days)

    exceptions: dict = defaultdict(list)
    for row in _rows(folder, "calendar_dates.txt"):
        svc = svc_no(_field(row, "service_id"))
        day = dt.datetime.strptime(_field(row, "date"), "%Y%m%d").date()
        kind = _field(row, "exception_type")
        if kind in ("1", "2"):
            exceptions[day.toordinal()].append((svc, int(kind)))

    calendar = [calendar_raw.get(i) for i in range(len(service_index))]

    # Frequencies -----------------------------------------------------------
    frequencies = defaultdict(list)
    for row in _rows(folder, "frequencies.txt"):
        tid = _field(row, "trip_id")
        try:
            start = parse_clock(_field(row, "start_time"))
            end = parse_clock(_field(row, "end_time"))
            headway = int(_field(row, "headway_secs"))
        except ValueError:
            warnings.append(f"bad frequencies row for trip {tid!r} ignored")
            continue
        if headway <= 0:
            warnings.append(f"non-positive headway for trip {tid!r} ignored")
            continue
        frequencies[tid].append((start, end, headway))

    # Stop times -----------------------------------------------------------
    stop_rows = defaultdict(list)   # trip_id -> [(seq, stop number, arr, dep)]
    skipped_rows = 0
    for row in _rows(folder, "stop_times.txt", required=True):
        tid = _field(row, "trip_id")
        sidx = stop_index.get(_field(row, "stop_id"))
        if tid not in trip_info or sidx is None:
            skipped_rows += 1
            continue
        try:
            seq = int(_field(row, "stop_sequence"))
        except ValueError:
            skipped_rows += 1
            continue
        arr_t = _field(row, "arrival_time")
        dep_t = _field(row, "departure_time")
        stop_rows[tid].append((
            seq, sidx,
            parse_clock(arr_t) if arr_t else None,
            parse_clock(dep_t) if dep_t else None,
        ))
    if skipped_rows:
        warnings.append(f"{skipped_rows} stop_times rows skipped (unknown trip or stop)")

    # Build trip runs and connections ----------------------------------------
    c_dep, c_arr, c_dstop, c_astop, c_trip, c_seq, c_svc = [], [], [], [], [], [], []
    trip_ids, trip_routes, trip_end = [], [], []

    def add_run(name, route, svc, stops, arrs, deps):
        run = len(trip_ids)
        trip_ids.append(name)
        trip_routes.append(route)
        trip_end.append(arrs[-1])
        for i in range(len(stops) - 1):
            c_dep.append(deps[i])
            c_arr.append(arrs[i + 1])
            c_dstop.append(stops[i])
            c_astop.append(stops[i + 1])
            c_trip.append(run)
            c_seq.append(i)
            c_svc.append(svc)

    for tid in trip_order:
        route, svc = trip_info[tid]
        rows = stop_rows.get(tid)
        if not rows or len(rows) < 2:
            warnings.append(f"trip {tid!r} has fewer than two stops; ignored")
            continue
        rows.sort()
        stops = [r[1] for r in rows]
        arrs = [r[2] for r in rows]
        deps = [r[3] for r in rows]
        if not _fill_times(arrs, deps):
            warnings.append(f"trip {tid!r} has no usable times; ignored")
            continue
        if any(arrs[i] > deps[i] or deps[i] > arrs[i + 1] for i in range(len(stops) - 1)) \
                or any(arrs[i] > deps[i] for i in range(len(stops))):
            warnings.append(f"trip {tid!r} has times going backwards; ignored")
            continue
        if tid in frequencies:
            base0 = deps[0]
            for start, end, headway in frequencies[tid]:
                n = 0
                t = start
                while t < end:
                    shift = t - base0
                    add_run(f"{tid}#{n}", route, svc, stops,
                            [x + shift for x in arrs], [x + shift for x in deps])
                    n += 1
                    t += headway
        else:
            add_run(tid, route, svc, stops, arrs, deps)

    # Sort connections by departure time (counting-free: stable sort on key).
    order = sorted(range(len(c_dep)), key=c_dep.__getitem__)

    def arr_of(values, typecode="i"):
        return array(typecode, [values[i] for i in order])

    dep = arr_of(c_dep)
    arr = arr_of(c_arr)
    dep_stop = arr_of(c_dstop)
    arr_stop = arr_of(c_astop)
    trip = arr_of(c_trip)
    seq = arr_of(c_seq)
    svc_arr = arr_of(c_svc)
    del c_dep, c_arr, c_dstop, c_astop, c_trip, c_seq, c_svc

    # Footpaths from transfers.txt -----------------------------------------
    footpath_map = [dict() for _ in stop_ids]
    for row in _rows(folder, "transfers.txt"):
        a = stop_index.get(_field(row, "from_stop_id"))
        b = stop_index.get(_field(row, "to_stop_id"))
        if a is None or b is None or a == b:
            continue
        kind = _field(row, "transfer_type") or "0"
        if kind == "3":
            continue                # transfer not possible
        secs = 0
        if kind == "2":
            try:
                secs = int(_field(row, "min_transfer_time") or 0)
            except ValueError:
                secs = 0
        if b not in footpath_map[a] or secs < footpath_map[a][b]:
            footpath_map[a][b] = secs
    footpaths = _walk_closure(footpath_map, max_walk)

    return Timetable(
        stop_ids=stop_ids,
        stop_names=stop_names,
        stop_index=stop_index,
        trip_ids=trip_ids,
        trip_routes=trip_routes,
        trip_end=trip_end,
        service_index=service_index,
        calendar=calendar,
        exceptions=dict(exceptions),
        dep=dep,
        arr=arr,
        dep_stop=dep_stop,
        arr_stop=arr_stop,
        trip=trip,
        seq=seq,
        svc=svc_arr,
        footpaths=footpaths,
        warnings=warnings,
    )
