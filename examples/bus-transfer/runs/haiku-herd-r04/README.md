# busplanner

Earliest-arrival journeys on a city bus network. Python 3 standard library only.

## Network file

One line per item. Lines starting with `#` and blank lines are ignored.

```
stop <id> [<name>]          a stop; the name may contain spaces; default name is the id
route <id>                  starts a route; the trips below belong to it
trip <trip-id> <stop> <time> <stop> <time> ...   a trip with its stops and times in order
```

Times are `HH:MM` or `HH:MM:SS`. Hours may pass 24 (`25:10` is 01:10 the next morning).

## Command line

```
python3 -m busplanner NETWORK FROM TO TIME [--min-transfer MIN]
```

- `FROM` and `TO` are a stop id or a stop name. An id wins over a name. A name shared by several stops is refused.
- `TIME` is the departure time, `HH:MM`, `HH:MM:SS` or `H:MM`.
- `--min-transfer MIN` is the minutes needed to change buses (default 3, 0 allowed).

Output on success (exit 0):

```
arrive 08:30
ride R1 T1 A 08:00 -> B 08:10
change at B
ride R2 T2 B 08:13 -> D 08:30
```

- No journey possible: `no journey possible from X to Y departing T` on stderr, exit 1.
- Bad input (missing file, malformed line, unknown stop, bad time, ...): one `error:` line on stderr, exit 2.

## Library

```python
from busplanner import load_network, plan

network = load_network("city.txt")
journey = plan(network, "A", "D", "08:00", min_transfer=3)  # None when no journey is possible
if journey is not None:
    print(journey.arrive, [(leg.trip, leg.board_stop, leg.alight_stop) for leg in journey.legs])
```

## Method

Connection Scan: all connections (one bus between two consecutive stops of a trip) are sorted by
departure time and scanned once from the departure time on. The scan stops as soon as the
destination's arrival time is earlier than the next departure. No paths are enumerated.

A change means boarding a different trip at the same stop. It needs `--min-transfer` minutes
after the arrival. Staying on the same trip costs nothing.

## Tests

```
python3 -m unittest discover -s tests -t . -p 'test_*.py'
```

## Known limits

- One service day only; no walking between different stops; one time per stop (no separate arrival and departure).
- The minimum change time is the same at every stop.
- Speed is measured on a generated network of 5000 stops, 30000 trips and about 600000 stop times.
