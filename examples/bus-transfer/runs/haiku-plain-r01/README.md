# busplan — earliest-arrival journey planner for bus networks

Given a GTFS feed (stops, routes, trips and their timetables), an origin stop, a
destination stop and a departure time, `busplan` finds the journey that arrives
earliest: which buses to take, where to change, and how long each wait is. If no
journey exists it says why.

```sh
go build -o busplan ./cmd/busplan

./busplan -gtfs ./city-gtfs \
  -from "Central Station" -to "General Hospital" \
  -date 2026-11-30 -time 07:55 -min-change 3m
```

Example output:

```
Earliest arrival 08:25:00 (25m00s after leaving 08:00:00), 2 leg(s)

  Bus 1  board Central Station at 08:00:00, alight Market Square at 08:08:00
  Change at Market Square: wait 7m00s
  Bus 2  board Market Square at 08:15:00, alight General Hospital at 08:25:00

2 bus(es), arriving at General Hospital on 2026-11-30
```

When no journey exists, the reason is given, for example:

```
No journey: "Central Station" and "General Hospital" are connected on 2026-11-30, but no bus can be caught departing at or after 08:05:00 (with a 3 min minimum change time). The earliest journey of that day leaves at 08:00:00 and arrives at 08:25:00.
```

Exit codes: `0` journey found, `1` no journey, `2` bad input (unknown stop, bad time).

`-from` and `-to` accept a `stop_id`, or a stop name. A name that matches several
stops (for example two platforms called "Harbour") is used for all of them.

## Input

A GTFS folder. Required: `stops.txt`, `trips.txt`, `stop_times.txt`. Optional:
`routes.txt`, `calendar.txt`, `calendar_dates.txt`, `frequencies.txt`,
`transfers.txt`. Times may exceed 24:00:00 for trips that run past midnight.
Missing intermediate times are interpolated; a trip whose first or last stop has
no time is skipped and counted in the warnings.

## How it works

The search is the Connection Scan Algorithm. Every bus hop in the network
(“from stop A at time t to stop B at time t'”) is sorted by departure time, and a
single pass over the hops that depart after the requested time computes the
earliest arrival at every stop. The pass stops as soon as no later hop can beat
the best arrival found. It needs no preprocessing per query, and the cost grows
with the number of hops after the departure time, not with the number of stops.

Rules:

- **Minimum change time.** Every change of bus needs at least `-min-change`
  (default 3 minutes) between getting off and the next bus leaving. Staying on
  the same bus needs no buffer.
- **Walking between nearby stops.** Stops within `-max-walk` metres (default
  400 m, straight line, at `-walk-speed` 1.2 m/s) are linked, and so are the
  `transfers.txt` pairs. Walking counts as a change, so it also takes the minimum
  change time. Walking at the very start or end of the journey needs no buffer.
- **Services.** A trip runs on the dates given by `calendar.txt` and
  `calendar_dates.txt`. Trips that started the previous service day and run past
  midnight are included.
- **Frequencies.** A `frequencies.txt` entry is expanded into one run per
  headway step.

Journeys are checked against an independent brute-force reference in the tests
(see below).

## Code layout

- `internal/network`: the immutable timetable, the walking closure, and the
  search (`plan.go`) with the reasons it gives when no journey exists.
- `internal/gtfs`: reads a GTFS folder into the network.
- `cmd/busplan`: the command line tool.

## Tests

```sh
go test ./...
go test -run '^$' -bench . ./internal/network/
```

- `TestMatchesReferenceOnRandomNetworks` compares the search with a simple
  fixed-point reference on 400 random timetables and 10,000 queries (with
  walking, midnight-crossing trips, cancelled dates and previous-day services),
  and checks every returned journey: legs chain together, each bus exists in the
  timetable, and each change respects the minimum change time.
- The fixed tests cover a too-tight change, a change on the same stop, walking,
  walk-only and same-stop journeys, the three reasons for "no journey", and
  times after midnight.
- The GTFS tests cover calendars, a removed date, two platforms with one name,
  interpolated times, frequencies and the no-journey cases.

Measured here (Apple silicon laptop): loading a generated feed with 380,000
hops takes about 0.3 s. A query on a synthetic city of 10,000 stops and 300,000
hops takes about 0.2–0.3 ms.

## Limits

- Earliest arrival only. Ties are broken arbitrarily; no fewest-transfers or
  latest-departure optimisation.
- No real-time updates (GTFS-Realtime), no fares, no accessibility filters.
- Walking is straight-line distance times a speed, not a street network.
- `stop_id`s are used as they are; parent stations are not modelled, and
  platforms are linked only through walking or `transfers.txt`.
- A `-min-change` of 0 is treated as one second, so bus connections never depend
  on the order of equal timestamps.
- Frequency runs are expanded per departure, so very short headways on large
  networks use more memory.
