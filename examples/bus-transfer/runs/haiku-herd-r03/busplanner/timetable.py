"""Read a bus network from plain data and index it for the planner.

A network is a JSON object::

    {"stops":  [{"id": "A", "name": "Alpha"}, ...],
     "routes": [{"id": "R1", "stops": ["A", "B"],
                 "trips": [{"id": "T1", "times": ["08:05", "08:20"]}]}, ...]}

Each entry in ``times`` is one stop of the trip: ``"HH:MM"``, ``"HH:MM:SS"``
(arrival equals departure) or ``{"arrive": ..., "depart": ...}``. Hours may
exceed 23 for times after midnight. Any malformed part refuses the whole
network: nothing is dropped silently.
"""

import re


class NetworkError(ValueError):
    """The network data is malformed, so nothing is planned from it."""


class QueryError(ValueError):
    """A query names a stop that cannot be resolved to exactly one stop."""


_TIME = re.compile(r"(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?")


def parse_time(value, what="time"):
    """Return seconds after midnight for ``HH:MM`` or ``HH:MM:SS`` text."""
    if not isinstance(value, str):
        raise NetworkError(f"{what} must be text such as 08:05, not {value!r}")
    match = _TIME.fullmatch(value.strip())
    if match is None:
        raise NetworkError(f"{what} {value!r} is not HH:MM or HH:MM:SS")
    hours, minutes = int(match.group(1)), int(match.group(2))
    seconds = int(match.group(3) or 0)
    if minutes > 59 or seconds > 59:
        raise NetworkError(f"{what} {value!r} has minutes or seconds above 59")
    return hours * 3600 + minutes * 60 + seconds


def format_time(seconds):
    """Return ``HH:MM``, or ``HH:MM:SS`` when there are seconds."""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if secs:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{hours:02d}:{minutes:02d}"


def _text(value, what):
    if not isinstance(value, str) or value == "":
        raise NetworkError(f"{what} must be non-empty text, not {value!r}")
    return value


def _trip_times(trip_id, route_id, entries, path_len):
    """Return ``[(arrive, depart), ...]`` in seconds, refusing any bad entry."""
    if not isinstance(entries, list) or len(entries) != path_len:
        count = len(entries) if isinstance(entries, list) else "no list of"
        raise NetworkError(
            f"trip {trip_id!r} of route {route_id!r} has {count} times "
            f"but its route has {path_len} stops"
        )
    pairs = []
    for position, entry in enumerate(entries, 1):
        where = f"trip {trip_id!r} of route {route_id!r} at position {position}"
        if isinstance(entry, str):
            arrive = depart = parse_time(entry, where)
        elif isinstance(entry, dict) and set(entry) == {"arrive", "depart"}:
            arrive = parse_time(entry["arrive"], f"{where} arrive")
            depart = parse_time(entry["depart"], f"{where} depart")
        else:
            raise NetworkError(
                f"{where} must be a time or an object with 'arrive' and 'depart'"
            )
        if arrive > depart:
            raise NetworkError(f"{where} arrives after it departs")
        if pairs and arrive < pairs[-1][1]:
            raise NetworkError(
                f"times decrease in trip {trip_id!r} of route {route_id!r} "
                f"at position {position}"
            )
        pairs.append((arrive, depart))
    return pairs


class Timetable:
    """A validated network with the flat arrays the planner scans.

    Connections are single hops of one trip between consecutive stops. They
    are sorted by departure time (then by position in the trip), which is the
    order a single forward pass needs.
    """

    def __init__(self, network):
        if not isinstance(network, dict):
            raise NetworkError("the network must be a JSON object with 'stops' and 'routes'")
        stops = network.get("stops")
        routes = network.get("routes")
        if not isinstance(stops, list) or not isinstance(routes, list):
            raise NetworkError("the network needs a 'stops' list and a 'routes' list")

        self.stop_ids = []
        self.stop_names = []
        self._stop_index = {}
        for number, stop in enumerate(stops, 1):
            if not isinstance(stop, dict):
                raise NetworkError(f"stop {number} must be an object")
            stop_id = _text(stop.get("id"), f"stop {number} id")
            if stop_id in self._stop_index:
                raise NetworkError(f"duplicate stop id {stop_id!r}")
            name = stop.get("name", stop_id)
            if not isinstance(name, str):
                raise NetworkError(f"name of stop {stop_id!r} must be text")
            self._stop_index[stop_id] = len(self.stop_ids)
            self.stop_ids.append(stop_id)
            self.stop_names.append(name)

        self._name_index = {}
        for index, name in enumerate(self.stop_names):
            self._name_index.setdefault(name, []).append(index)

        self.trip_id = []
        self.trip_route = []
        route_ids = set()
        trip_ids = set()
        connections = []
        for number, route in enumerate(routes, 1):
            if not isinstance(route, dict):
                raise NetworkError(f"route {number} must be an object")
            route_id = _text(route.get("id"), f"route {number} id")
            if route_id in route_ids:
                raise NetworkError(f"duplicate route id {route_id!r}")
            route_ids.add(route_id)
            route_stops = route.get("stops")
            if not isinstance(route_stops, list) or not route_stops:
                raise NetworkError(f"route {route_id!r} needs a non-empty 'stops' list")
            path = []
            for stop_id in route_stops:
                if not isinstance(stop_id, str) or stop_id not in self._stop_index:
                    raise NetworkError(f"route {route_id!r} uses unknown stop {stop_id!r}")
                path.append(self._stop_index[stop_id])
            trips = route.get("trips", [])
            if not isinstance(trips, list):
                raise NetworkError(f"'trips' of route {route_id!r} must be a list")
            for trip in trips:
                if not isinstance(trip, dict):
                    raise NetworkError(f"a trip of route {route_id!r} must be an object")
                trip_id = _text(trip.get("id"), f"a trip of route {route_id!r} id")
                if trip_id in trip_ids:
                    raise NetworkError(f"duplicate trip id {trip_id!r}")
                trip_ids.add(trip_id)
                pairs = _trip_times(trip_id, route_id, trip.get("times"), len(path))
                trip_no = len(self.trip_id)
                self.trip_id.append(trip_id)
                self.trip_route.append(route_id)
                for position in range(len(path) - 1):
                    connections.append((
                        pairs[position][1], position, trip_no,
                        path[position], path[position + 1], pairs[position + 1][0],
                    ))

        connections.sort()
        self.n_trips = len(self.trip_id)
        self.c_dep = [c[0] for c in connections]
        self.c_trip = [c[2] for c in connections]
        self.c_from = [c[3] for c in connections]
        self.c_to = [c[4] for c in connections]
        self.c_arr = [c[5] for c in connections]

    def resolve(self, text):
        """Return the index of the stop named by its id, or by a unique name."""
        if not isinstance(text, str):
            raise QueryError(f"a stop must be given as text, not {text!r}")
        if text in self._stop_index:
            return self._stop_index[text]
        matches = self._name_index.get(text, [])
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            ids = ", ".join(self.stop_ids[i] for i in matches)
            raise QueryError(f"stop name {text!r} is ambiguous ({ids}); use a stop id")
        raise QueryError(f"unknown stop {text!r}")
