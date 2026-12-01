# busplan

Earliest-arrival journey planner for a bus network published as a GTFS feed.
Given a start stop, a destination and a departure time on a service date, it
returns the journey that arrives earliest: which buses to take, and where to
change. It reports clearly when no journey exists, and why.

No external dependencies; Go 1.22+.

## Usage

```sh
go build -o busplan ./cmd/busplan

./busplan -feed ./feed -from "Central" -to "Hospital" -date 2026-12-02 -time 08:30
./busplan -feed ./feed -from s17 -to s203 -time 17:45 -min-change 4m
```

- `-from` / `-to`: a `stop_id`, or a stop name (case-insensitive). A name that
  is not exact must match exactly one stop name. A name shared by several
  stops means "any of those stops".
- `-date`: service date, default today. `-time`: earliest departure, default now.
- `-min-change`: minimum time between getting off one bus and boarding the next,
  default `3m`.

Example output:

```
Journey from Central to Airport on 2026-12-02
Leave 08:00, arrive 08:45 (45 min, 2 bus(es), 1 change(s))

1. Bus 12 towards Uptown
   08:00 Central  ->  08:10 Market  (1 stop)
   change at Market, waiting 4 min

2. Bus 7 towards Airport
   08:14 Market  ->  08:45 Airport  (2 stops)
```

Failures, with exit status 1, say which of these happened:

- the two stops are not linked by any route, even ignoring timetables;
- no buses run on that date;
- no bus leaves the start at or after the requested time;
- buses link the stops, but no combination on that day reaches the destination
  while keeping the minimum change time.

Unknown or ambiguous stop names exit with status 2.

## Input

A standard GTFS feed directory. Read:

| File | Required | Used for |
|---|---|---|
| `stops.txt` | yes | stop ids and names |
| `trips.txt` | yes | trip → route, service |
| `stop_times.txt` | yes | the timetable; pickup_type and drop_off_type |
| `routes.txt` | no | route names shown to the user |
| `calendar.txt` | no | which weekdays a service runs, and its date range |
| `calendar_dates.txt` | no | added and removed service dates |
| `frequencies.txt` | no | headway-based trips, expanded into one run per departure |

Times past 24:00:00 are supported, so a bus that leaves at 25:10 on one
service day is found by a query on the previous day, as GTFS intends.

Missing arrival or departure times in `stop_times.txt` are filled from the
other value (or from the previous stop when both are missing).

## How it works

[`internal/journey`](internal/journey) implements the Connection Scan
Algorithm. The timetable is flattened into connections (one bus between two
consecutive stops), sorted by departure time. A query:

1. finds the connections of the query day and of the previous day (for trips
   after midnight), by a binary search and a merge, skipping inactive services;
2. scans them once in time order, boarding a bus when a passenger can be at
   its stop in time, and recording for each stop the earliest moment a
   passenger can board there (arrival plus the minimum change time, or the
   departure time at the start stop);
3. stops as soon as the next connection cannot arrive earlier than the best
   arrival found;
4. rebuilds the journey by following the boarding records backwards.

Rules:

- Changing buses needs at least `-min-change` between the arrival and the next
  boarding. Staying on the same bus never needs a change.
- The start stop needs no waiting allowance: you are already there.
- A bus can be boarded only where `pickup_type` allows and left only where
  `drop_off_type` allows.

The planner returns the earliest arrival; among journeys arriving then, it
does not minimize the number of changes.

## Speed

Queries on a synthetic network of 20,000 stops and 20,000 trips (about 250,000
connections) take about 0.4 ms each on an Apple M-series Mac
(`go test -bench . ./internal/journey`). Reuse one `journey.Planner` per
goroutine to avoid reallocating scratch memory. Loading a feed is linear in
its size and is done once per process.

A query that cannot be answered scans as far as the day's connections go, so
its cost is bounded by the number of connections on that day.

## Tests

```sh
go test ./...
```

- Unit tests on a small example feed in `testdata/example`: direct trips,
  changes, the minimum change boundary, frequencies, trips past midnight,
  calendar exceptions, and each failure reason.
- A randomized test that compares the planner with a slow fixpoint reference
  on 400 random networks, and checks every journey it returns for valid trips,
  change times and stops.

## Limits

- Walking between stops is not modelled. Only changes at the same stop are
  considered, and `transfers.txt` is ignored.
- Per-stop minimum change times from `transfers.txt` are not used; one global
  `-min-change` applies.
- Real-time updates, cancellations and delays are not used. Only the static
  timetable.
- `pickup_type` 2 and 3 (on-request pickup) are treated as boardable.
- Journeys are chosen by arrival time only. Ties are broken arbitrarily.
- Stop names are matched as text. Use `stop_id` when names are not unique.
