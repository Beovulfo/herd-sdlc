"""Earliest arrival by Connection Scan, with a minimum time to change buses.

A change is boarding a different trip at the same stop. Staying on a trip costs nothing.
Boarding at the start stop needs no margin: the start time is the earliest boarding time.
"""

from bisect import bisect_left

from .network import BadInput, parse_time


class Leg:
    """One ride on one trip, from a boarding stop to an alighting stop."""

    __slots__ = ("route", "trip", "board_stop", "board_time", "alight_stop", "alight_time", "prev")

    def __init__(self, route, trip, board_stop, board_time, alight_stop, alight_time, prev):
        self.route = route
        self.trip = trip
        self.board_stop = board_stop
        self.board_time = board_time
        self.alight_stop = alight_stop
        self.alight_time = alight_time
        self.prev = prev  # the Leg that brought us to board_stop, or None at the start


class Journey:
    def __init__(self, origin, destination, depart, arrive, legs):
        self.origin = origin
        self.destination = destination
        self.depart = depart
        self.arrive = arrive
        self.legs = legs


def plan(network, origin, destination, depart, min_transfer=3):
    """Return the journey that arrives earliest, or None when no journey is possible.

    origin and destination are stop ids or names. depart is 'HH:MM[:SS]' or seconds.
    min_transfer is in minutes.
    """
    if min_transfer < 0:
        raise BadInput("minimum change time must be 0 or more")
    margin = round(min_transfer * 60)
    start = network.resolve(origin)
    goal = network.resolve(destination)
    when = parse_time(depart) if isinstance(depart, str) else int(depart)
    if start == goal:
        return Journey(start, goal, when, when, [])

    conns, departures = network.connections()
    trips = network.trips
    # arrive[s]: earliest arrival at s. At the start, the margin cancels out: ready at `when`.
    arrive = {start: when - margin}
    leg_at = {start: None}
    on_trip = {}  # trip index -> (board stop, board time, leg that reached the board stop, position)
    count = len(conns)
    i = bisect_left(departures, when)
    while i < count:
        now = conns[i][0]
        best = arrive.get(goal)
        if best is not None and now >= best:
            break
        j = i + 1
        while j < count and conns[j][0] == now:
            j += 1
        # Connections that leave at the same time can depend on each other (zero-length rides),
        # so repeat the group until nothing changes.
        changed = True
        while changed:
            changed = False
            for k in range(i, j):
                _, index, position, u, v, arrival = conns[k]
                boarded = on_trip.get(index)
                if boarded is None or position < boarded[3]:
                    # Board here if that is possible, and earlier in the trip than any boarding so far.
                    reached = arrive.get(u)
                    if reached is not None and reached + margin <= now:
                        boarded = (u, now, leg_at[u], position)
                        on_trip[index] = boarded
                        changed = True
                if boarded is None or position < boarded[3]:
                    continue  # not on this trip at this stop
                previous = arrive.get(v)
                if previous is None or arrival < previous:
                    trip = trips[index]
                    arrive[v] = arrival
                    leg_at[v] = Leg(trip.route, trip.id, boarded[0], boarded[1], v, arrival, boarded[2])
                    changed = True
        i = j

    if goal not in arrive or goal == start:
        return None
    legs = []
    leg = leg_at[goal]
    while leg is not None:
        legs.append(leg)
        leg = leg.prev
    legs.reverse()
    return Journey(start, goal, when, arrive[goal], legs)
