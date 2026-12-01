# busplanner

Earliest-arrival journeys on a bus network. Given a start stop, a destination
and a departure time, it finds the journey that arrives earliest, with the
buses to take and the stops where you change.

## Input

One JSON file:

```json
{"stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Bravo"}],
 "routes": [{"id": "R1", "stops": ["A", "B"],
             "trips": [{"id": "T1", "times": ["08:05", "08:20"]}]}]}
```

- Each trip gives one time per stop of its route, in order.
- A time is `"HH:MM"`, `"HH:MM:SS"` (arrival equals departure), or
  `{"arrive": ..., "depart": ...}` for a bus that waits at the stop.
- Hours may exceed 23 for times after midnight (`"24:10"`).
- Times must not go back along a trip. Any malformed entry refuses the whole
  file with a message; nothing is dropped silently.

## Use

```sh
python3 -m busplanner NETWORK.json FROM TO TIME [--json] [--min-transfer MIN]
```

- `FROM` and `TO` are stop ids, or stop names when the name is unique.
- `TIME` is `8:00`, `08:00` or `08:00:00`.
- `--min-transfer` is the minimum minutes between two buses (default 3).

Output:

```
R1/T1 A 08:05 -> B 08:20
change at B
R2/T3 B 08:25 -> C 08:50
arrive C 08:50
```

Exit codes: `0` journey found, `2` no journey (the reason is printed on a
second line: `unreachable`, `no-service-after-departure` or
`missed-by-transfer`), `1` bad input or query.

## Library

```python
from busplanner import plan
journey = plan(network, "A", "C", "08:00", min_transfer=180)
if journey.found:
    for leg in journey.legs: ...
else:
    print(journey.explanation)
```

## Method

A connection scan: one forward pass over the hops of all trips in departure
order, keeping the earliest arrival at each stop. The scan stops once no later
hop can arrive earlier. Cost grows with the number of hops after the departure
time, so it stays fast on large networks.

## Limits

- One service day; no calendars, fares or multiple days.
- A change happens at one stop id only; no walking between stops.
- The minimum change time applies whenever the next bus is a different trip.

## Tests

```sh
python3 -m unittest discover -s tests -t .
```
