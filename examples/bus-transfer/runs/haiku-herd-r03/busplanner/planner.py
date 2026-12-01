"""Earliest-arrival journeys by a connection scan.

The scan walks the connections in departure order once. A trip is "boarded"
at its first connection that can be caught: the rider reached that stop
``min_transfer`` seconds before the departure, or the stop is the origin.
Once boarded, the trip's later connections are taken without any margin.
Each stop keeps only its earliest arrival, which is enough because a later
arrival can never allow a bus that an earlier one misses.
"""

from bisect import bisect_left
from dataclasses import dataclass, field

from .timetable import Timetable, format_time, parse_time

DEFAULT_MIN_TRANSFER = 180  # seconds

REASON_UNREACHABLE = "unreachable"
REASON_NO_SERVICE_AFTER = "no-service-after-departure"
REASON_MISSED_BY_TRANSFER = "missed-by-transfer"


@dataclass
class Leg:
    """One trip ridden from a board stop to an alight stop."""

    route: str
    trip: str
    board: str
    board_time: int
    alight: str
    alight_time: int


@dataclass
class Journey:
    """The answer to one query. ``found`` False means no journey exists."""

    found: bool
    origin: str
    destination: str
    depart: int
    arrival: int | None = None
    legs: list = field(default_factory=list)
    reason: str | None = None
    explanation: str | None = None

    @property
    def changes(self):
        """Stop ids where one bus is left for the next."""
        return [leg.alight for leg in self.legs[:-1]]


def plan(source, origin, destination, depart, min_transfer=DEFAULT_MIN_TRANSFER):
    """Return the journey from ``origin`` to ``destination`` that arrives earliest.

    ``source`` is a network dict or a ``Timetable``. ``origin`` and
    ``destination`` are stop ids or unique stop names. ``depart`` is seconds
    after midnight or ``HH:MM[:SS]`` text. ``min_transfer`` is in seconds.
    """
    timetable = source if isinstance(source, Timetable) else Timetable(source)
    if isinstance(min_transfer, bool) or not isinstance(min_transfer, int) or min_transfer < 0:
        raise ValueError("the minimum change time must be a whole number of seconds, 0 or more")
    if isinstance(depart, str):
        depart = parse_time(depart, "departure time")
    if isinstance(depart, bool) or not isinstance(depart, int):
        raise ValueError(f"departure time must be HH:MM, not {depart!r}")

    start = timetable.resolve(origin)
    end = timetable.resolve(destination)
    names = (timetable.stop_ids[start], timetable.stop_ids[end])
    if start == end:
        return Journey(True, names[0], names[1], depart, depart, [])

    journey = _scan(timetable, start, end, depart, min_transfer, names)
    if journey is not None:
        return journey

    if min_transfer > 0 and _scan(timetable, start, end, depart, 0, names) is not None:
        reason = REASON_MISSED_BY_TRANSFER
        explanation = (
            f"a journey exists only if changes take less than {min_transfer} s; "
            f"no journey keeps {min_transfer} s between buses"
        )
    elif depart > 0 and _scan(timetable, start, end, 0, min_transfer, names) is not None:
        reason = REASON_NO_SERVICE_AFTER
        explanation = (
            f"no bus leaves {names[0]} for {names[1]} at or after "
            f"{format_time(depart)}; earlier buses do connect them"
        )
    else:
        reason = REASON_UNREACHABLE
        explanation = f"no bus route connects {names[0]} to {names[1]}"
    return Journey(False, names[0], names[1], depart, None, [], reason, explanation)


def _scan(timetable, start, end, depart, min_transfer, names):
    """Connection scan from ``start``; return the earliest journey or None."""
    c_dep, c_arr = timetable.c_dep, timetable.c_arr
    c_from, c_to, c_trip = timetable.c_from, timetable.c_to, timetable.c_trip

    earliest = [None] * len(timetable.stop_ids)
    source = [-2] * len(timetable.stop_ids)    # connection that set earliest[stop]; -1 origin
    earliest[start] = depart - min_transfer    # boarding at the origin needs no change
    source[start] = -1
    board = [-1] * timetable.n_trips           # connection where a trip was boarded
    pred = [-1] * timetable.n_trips            # connection the boarding came from (-1: origin)
    best = None
    best_conn = -1

    for conn in range(bisect_left(c_dep, depart), len(c_dep)):
        dep = c_dep[conn]
        if best is not None and dep >= best:
            break  # no later connection can arrive earlier
        trip = c_trip[conn]
        if board[trip] < 0:
            stop = c_from[conn]
            ready = earliest[stop]
            if ready is None or ready + min_transfer > dep:
                continue
            board[trip] = conn
            pred[trip] = source[stop]
        stop = c_to[conn]
        arrive = c_arr[conn]
        if earliest[stop] is None or arrive < earliest[stop]:
            earliest[stop] = arrive
            source[stop] = conn
            if stop == end:
                best = arrive
                best_conn = conn

    if best is None:
        return None

    legs = []
    alight_stop, alight_time = end, best
    trip = c_trip[best_conn]
    while True:
        boarded = board[trip]
        legs.append(Leg(
            route=timetable.trip_route[trip],
            trip=timetable.trip_id[trip],
            board=timetable.stop_ids[c_from[boarded]],
            board_time=c_dep[boarded],
            alight=timetable.stop_ids[alight_stop],
            alight_time=alight_time,
        ))
        previous = pred[trip]
        if previous < 0:
            break
        alight_stop, alight_time = c_to[previous], c_arr[previous]
        trip = c_trip[previous]
    legs.reverse()
    return Journey(True, names[0], names[1], depart, best, legs)
