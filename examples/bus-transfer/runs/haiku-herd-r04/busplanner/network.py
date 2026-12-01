"""Reading a network file: stops, routes and timetables."""

import re


class BadInput(ValueError):
    """The input is wrong, so the planner refuses it with a clear message."""


_TIME = re.compile(r"([0-9]{1,3}):([0-5][0-9])(?::([0-5][0-9]))?\Z")


def parse_time(text):
    """Return seconds after midnight for HH:MM, HH:MM:SS or H:MM (hours may pass 24)."""
    match = _TIME.match(text)
    if match is None:
        raise BadInput(f"bad time '{text}', use HH:MM or HH:MM:SS")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds or 0)


def format_time(seconds):
    """Return HH:MM, or HH:MM:SS when the seconds are not zero."""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if secs:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{hours:02d}:{minutes:02d}"


class Trip:
    """One bus trip: its route, its stops in order and the time at each stop."""

    __slots__ = ("id", "route", "stops", "times")

    def __init__(self, trip_id, route, stops, times):
        self.id = trip_id
        self.route = route
        self.stops = stops
        self.times = times


class Network:
    """Stops (id -> name) and trips. Connections are built once, on first use."""

    def __init__(self, stops, trips):
        self.stops = stops
        self.trips = trips
        self._by_name = {}
        for stop_id, name in stops.items():
            self._by_name.setdefault(name, []).append(stop_id)
        self._connections = None
        self._departures = None

    def resolve(self, token):
        """Return the stop id for a stop id or a stop name. An id wins over a name."""
        if token in self.stops:
            return token
        matches = self._by_name.get(token, [])
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise BadInput(f"unknown stop '{token}'")
        raise BadInput(
            f"stop name '{token}' is shared by {len(matches)} stops "
            f"({', '.join(matches)}); use a stop id"
        )

    def connections(self):
        """Return (connections sorted by departure, their departure times).

        A connection is (departure, trip index, position in trip, from stop, to stop, arrival).
        """
        if self._connections is None:
            conns = []
            for index, trip in enumerate(self.trips):
                stops, times = trip.stops, trip.times
                for k in range(len(stops) - 1):
                    conns.append((times[k], index, k, stops[k], stops[k + 1], times[k + 1]))
            conns.sort()
            self._connections = conns
            self._departures = [c[0] for c in conns]
        return self._connections, self._departures


def parse_network(text):
    """Read the line format into a Network. Raise BadInput on any problem."""
    stops = {}
    trips = []
    trip_ids = set()
    route = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        where = f"line {number}"
        parts = line.split()
        keyword = parts[0]
        if keyword == "stop":
            fields = line.split(None, 2)
            if len(fields) < 2:
                raise BadInput(f"{where}: stop needs an id")
            stop_id = fields[1]
            name = fields[2].strip() if len(fields) == 3 else stop_id
            if stop_id in stops and stops[stop_id] != name:
                raise BadInput(f"{where}: stop {stop_id} is given twice with different names")
            stops[stop_id] = name
        elif keyword == "route":
            if len(parts) != 2:
                raise BadInput(f"{where}: route needs exactly one id")
            route = parts[1]
        elif keyword == "trip":
            if route is None:
                raise BadInput(f"{where}: trip before any route line")
            if len(parts) < 6 or len(parts) % 2:
                raise BadInput(f"{where}: trip needs an id and at least two stop-time pairs")
            trip_id = parts[1]
            if trip_id in trip_ids:
                raise BadInput(f"{where}: trip {trip_id} is given twice")
            trip_ids.add(trip_id)
            trip_stops = parts[2::2]
            times = []
            for stop_id, token in zip(trip_stops, parts[3::2]):
                try:
                    seconds = parse_time(token)
                except BadInput as error:
                    raise BadInput(f"{where}: {error}") from None
                if times and seconds < times[-1]:
                    raise BadInput(f"{where}: trip {trip_id} goes back in time at stop {stop_id}")
                times.append(seconds)
            trips.append(Trip(trip_id, route, trip_stops, times))
        else:
            raise BadInput(f"{where}: unknown line '{keyword}'")
    if not stops:
        raise BadInput("network file has no stops")
    for trip in trips:
        for stop_id in trip.stops:
            if stop_id not in stops:
                raise BadInput(f"trip {trip.id} uses unknown stop {stop_id}")
    return Network(stops, trips)


def load_network(path):
    """Read a network file from disk. Raise BadInput when it cannot be read."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as error:
        raise BadInput(f"cannot read {path}: {error.strerror}") from None
    except UnicodeDecodeError:
        raise BadInput(f"{path} is not a text file") from None
    return parse_network(text)
