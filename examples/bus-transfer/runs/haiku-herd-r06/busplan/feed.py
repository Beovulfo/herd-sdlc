"""Read a bus feed (JSON) and check it. Every refusal says what is wrong."""

import json
import re
from dataclasses import dataclass


class FeedError(Exception):
    """The feed cannot be used. The message says why."""


class QueryError(Exception):
    """A stop, time or change time in the question cannot be used."""


_TIME = re.compile(r"([0-9]{1,3}):([0-5][0-9])(?::([0-5][0-9]))?\Z")


def parse_time(text):
    """Seconds since the start of the service day.

    Accepts H:MM, HH:MM and HH:MM:SS. Hours may exceed 23 (25:10 is 01:10 the next morning).
    """
    m = _TIME.match(text) if isinstance(text, str) else None
    if m is None:
        raise ValueError(f"bad time {text!r}: write HH:MM or HH:MM:SS")
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3] or 0)


def format_time(sec):
    h, rest = divmod(int(sec), 3600)
    m, s = divmod(rest, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


@dataclass(frozen=True)
class Route:
    id: str
    stops: tuple  # stop indexes, in travel order (a stop may repeat)
    trips: tuple  # each trip: one (arrive, depart) pair of seconds per stop


class Feed:
    def __init__(self, stop_ids, names, routes):
        self.stop_ids = list(stop_ids)
        self.n_stops = len(self.stop_ids)
        self.index = {sid: i for i, sid in enumerate(self.stop_ids)}
        self.name_index = {}
        for sid, name in zip(self.stop_ids, names):
            self.name_index.setdefault(name, []).append(sid)
        self.routes = list(routes)
        # One entry per trip of every route: (route index, trip index in route).
        self.trip_meta = []
        # One entry per bus ride between neighbouring stops:
        # (depart, arrive, from index, to index, trip number, position in trip).
        conns = []
        for ri, route in enumerate(self.routes):
            for ti, trip in enumerate(route.trips):
                gid = len(self.trip_meta)
                self.trip_meta.append((ri, ti))
                for k in range(len(route.stops) - 1):
                    conns.append((trip[k][1], trip[k + 1][0], route.stops[k],
                                  route.stops[k + 1], gid, k))
        conns.sort(key=lambda c: (c[0], c[4], c[5]))
        self.connections = conns
        self.connection_deps = [c[0] for c in conns]

    def resolve(self, text):
        """Return the stop id for a stop id or a unique stop name."""
        if text in self.index:
            return text
        hits = self.name_index.get(text, [])
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise QueryError(f"unknown stop {text!r}: give a stop id or a stop name from the feed")
        raise QueryError(f"ambiguous stop name {text!r}: use one of the ids {', '.join(hits)}")


def load_feed(path):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise FeedError(f"cannot read feed {path!r}: {exc.strerror or exc}") from None
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise FeedError(f"feed {path!r} is not valid JSON: {exc}") from None
    return feed_from_data(data)


def _entry_pair(entry):
    if isinstance(entry, str):
        t = parse_time(entry)
        return t, t
    if isinstance(entry, list) and len(entry) == 2 and all(isinstance(x, str) for x in entry):
        return parse_time(entry[0]), parse_time(entry[1])
    raise ValueError(f"bad entry {entry!r}: a time, or a pair [arrive, depart]")


def feed_from_data(data):
    if not isinstance(data, dict):
        raise FeedError("feed must be a JSON object with 'stops' and 'routes'")
    stops_raw = data.get("stops")
    routes_raw = data.get("routes")
    if not isinstance(stops_raw, list) or not stops_raw:
        raise FeedError("feed needs a non-empty list 'stops'")
    if not isinstance(routes_raw, list):
        raise FeedError("feed needs a list 'routes' (it may be empty)")

    stop_ids, names = [], []
    seen = set()
    for n, stop in enumerate(stops_raw):
        if not isinstance(stop, dict) or not isinstance(stop.get("id"), str) \
                or not isinstance(stop.get("name"), str):
            raise FeedError(f"stop {n}: needs a string 'id' and a string 'name'")
        if stop["id"] in seen:
            raise FeedError(f"duplicate stop id {stop['id']!r}")
        seen.add(stop["id"])
        stop_ids.append(stop["id"])
        names.append(stop["name"])
    index = {sid: i for i, sid in enumerate(stop_ids)}

    route_ids = set()
    routes = []
    for r_no, route in enumerate(routes_raw):
        if not isinstance(route, dict) or not isinstance(route.get("id"), str):
            raise FeedError(f"route {r_no}: needs a string 'id'")
        rid = route["id"]
        if rid in route_ids:
            raise FeedError(f"duplicate route id {rid!r}")
        route_ids.add(rid)
        seq_raw = route.get("stops")
        if not isinstance(seq_raw, list) or len(seq_raw) < 2 \
                or not all(isinstance(x, str) for x in seq_raw):
            raise FeedError(f"route {rid!r}: 'stops' must list at least 2 stop ids")
        seq = []
        for x in seq_raw:
            if x not in index:
                raise FeedError(f"route {rid!r}: unknown stop {x!r}")
            seq.append(index[x])
        trips_raw = route.get("trips")
        if not isinstance(trips_raw, list):
            raise FeedError(f"route {rid!r}: 'trips' must be a list")
        trips = []
        for t_no, trip in enumerate(trips_raw):
            where = f"route {rid!r} trip {t_no}"
            if not isinstance(trip, list) or len(trip) != len(seq):
                raise FeedError(f"{where}: needs one entry per stop ({len(seq)})")
            pairs = []
            for k, entry in enumerate(trip):
                try:
                    pairs.append(_entry_pair(entry))
                except ValueError as exc:
                    raise FeedError(f"{where} stop {k}: {exc}") from None
            for k, (arr, dep) in enumerate(pairs):
                if arr > dep:
                    raise FeedError(f"{where} stop {k}: arrives after it departs")
                if k + 1 < len(pairs) and dep > pairs[k + 1][0]:
                    raise FeedError(f"{where}: times go backwards between stop {k} and {k + 1}")
            trips.append(tuple(pairs))
        routes.append(Route(rid, tuple(seq), tuple(trips)))
    return Feed(stop_ids, names, routes)
