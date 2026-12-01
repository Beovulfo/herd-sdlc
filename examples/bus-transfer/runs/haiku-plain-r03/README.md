# busplanner

Earliest-arrival journey planner for city bus networks, built on GTFS.

Give it a start stop, a destination and a departure time. It returns the
journey that arrives earliest, listing the buses to take and where to change.
If no journey exists, it says why.

- Reads standard GTFS feeds (any size, any timetable style).
- Pure Python standard library: nothing to install.
- Uses the Connection Scan Algorithm: one pass over the timetable in time order,
  stopping as soon as no later bus can arrive earlier.

## Quick start

```sh
python3 -m busplanner examples/sample-feed \
    --from "Central Station" --to "Airport" --depart "2026-12-01 07:00"
```

```
Central Station -> Airport, leaving 2026-12-01 07:00
Depart 07:00, arrive 08:07 (67 min, 1 change)
  Bus 1 [T1#0] 07:00 Central Station -> 07:12 Market Square (2 stops)
    Change at Market Square: arrive 07:12, next bus 07:40 (waits 28 min, minimum change 3 min)
  Bus 5 [T5b] 07:40 Market Square -> 08:07 Airport (2 stops)
```

Options:

| option | meaning | default |
|---|---|---|
| `--from`, `--to` | stop id, or stop name (case-insensitive). All stops with that name are used. | required |
| `--depart` | `YYYY-MM-DD HH:MM[:SS]`, or `HH:MM` for today | required |
| `--min-change` | minutes needed between getting off one bus and getting on the next | 3 |
| `--horizon-hours` | how far after departure a bus may leave and still be used | 24 |
| `--max-walk-min` | longest walk, in minutes, that chains several transfers | 15 |
| `--json` | print the result as JSON | off |

Exit status: 0 journey found, 1 no journey, 2 input error.

## Rules the planner follows

- **Change time.** After getting off a bus you need at least `--min-change`
  before the next bus leaves that stop. Staying on the same bus needs no change time.
- **Start.** You can take any bus leaving the start stop at or after the departure time.
- **Walking.** Stops linked in `transfers.txt` can be walked between. A walk
  counts as an arrival, so the change time applies after it. Walks through
  several stops are allowed up to `--max-walk-min`; explicit transfers are always used.
- **Overnight.** Times past midnight (`25:10:00`) work, including buses from the
  previous service day that run after midnight.
- **Earliest arrival.** The journey arrives as early as possible. Among
  journeys that arrive equally early, the one returned is not guaranteed to have
  the fewest changes.

## When there is no journey

The message says which of these holds:

- no bus leaves the start stop within the horizon;
- buses link the stops on that day, but none gets you there after your time
  (the message gives the earliest journey of the day);
- no bus connection links the stops on that day or the next.

## Feed support

Required: `stops.txt`, `trips.txt`, `stop_times.txt`.
Optional: `routes.txt` (names), `calendar.txt`, `calendar_dates.txt`,
`frequencies.txt` (headway-based services are expanded into individual runs),
`transfers.txt` (walking links; type 2 uses `min_transfer_time`, type 3 is ignored).

Stop times that are missing are filled in: a missing arrival or departure is
copied from the other, and stops with no time are interpolated. Trips with
missing or backwards times are skipped, and the skips are listed under
`feed_warnings` in the JSON output.

Not modelled: `shapes.txt`, fares, real-time updates, and walking to a stop
that is not in `transfers.txt` (add those links, or rely on the same stop).
Stops with the same `parent_station` are not treated as connected.

## Using it from Python

```python
from datetime import date
from busplanner import load_feed, plan, explain_no_journey

tt = load_feed("path/to/gtfs")               # once; it is the slow step
origins = [tt.stop_index["S1"]]
dests = [tt.stop_index["S5"]]
j = plan(tt, origins, dests, depart=7 * 3600, day=date(2026, 12, 1), min_change=180)
if j is None:
    print(explain_no_journey(tt, origins, dests, 7 * 3600, date(2026, 12, 1), 180))
else:
    print(j.arrive, j.changes, j.legs)
```

## Performance

Measured on a synthetic feed from `tools/make_synthetic_feed.py`: 10,000 stops,
1,500 routes, 45,000 bus runs, 1.08 million bus hops, 4.4 million walking links
(Python 3.13, this machine):

- Loading the feed: about 9 s (one pass over the files).
- Queries: median 93 ms, p90 132 ms, max 187 ms over 50 random
  origin/destination pairs at random times. Every one found a journey.

A query scans only buses that leave between the departure time and the
arrival found so far, so its cost depends on how dense the timetable is in that
window, not on the total size of the network. Pure Python; a compiled
implementation would be faster.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

- Unit tests for the rules above: change-time boundary, staying on a bus,
  overnight runs, calendars and exceptions, frequencies, walking, the walk cap,
  and the failure messages.
- A randomised comparison with an independent brute-force search (Dijkstra over
  bus positions) on 400 random networks and 2,400 queries. It checks the arrival
  time and the structure of each returned journey (change times, stop continuity).

## Layout

```
busplanner/
  gtfs.py      GTFS loading, calendars, frequencies, walking closure, connections
  planner.py   journey search and explanation of failures
  cli.py       command line
tests/test_planner.py
tools/make_synthetic_feed.py    large synthetic feeds for benchmarking
examples/sample-feed/           a small feed with every feature used
```
