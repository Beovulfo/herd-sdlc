# busplanner

Earliest-arrival journey planner for city bus networks, reading GTFS.

Given a start stop, a destination and a departure time, it finds the journey
that arrives earliest: which buses to take, and where to change. Every change
needs at least a minimum change time (default 3 minutes). If no journey
exists, it says why.

No dependencies beyond the Go standard library (Go 1.22+).

## Usage

```sh
go run ./cmd/journey -feed ./city-gtfs -from "Central Station" -to "Harbour" \
    -date 2026-12-01 -time 08:30

# options
#   -min-change 3        minutes needed between getting off and the next bus
#   -max-travel 24h      how far ahead to search for an arrival
#   -json                machine-readable output
```

Example output:

```
Journey from Harbour to University
Leave Harbour at 08:25, arrive 08:50 (50 min, 1 change(s))
  (wait 25 min at the start before the first bus)
1. Bus 2 Harbour Line: board at Harbour 08:25, get off at Market Square 08:35
   change at Market Square: wait 5 min, next bus departs 08:40
2. Bus 1 City Loop: board at Market Square 08:40, get off at University 08:50
```

When no journey exists it prints `No journey possible.` and the reason, for
example that no bus leaves the origin after the given time, that no bus
reaches the destination, or that buses connect the two but not with the
required change time. Exit status is 2 in that case.

Stop names are matched exactly (case-insensitive) first, then by part of the
name. Stop IDs also work. Ambiguous names are listed rather than guessed.

## Input

A GTFS feed directory with these files:

| File | Required | Used for |
|---|---|---|
| `stops.txt` | yes | stop_id, stop_name, coordinates |
| `routes.txt` | yes | route names for display |
| `trips.txt` | yes | route_id, service_id, trip_id |
| `stop_times.txt` | yes | arrival and departure times at each stop |
| `calendar.txt` | one of these two | weekly service and date range |
| `calendar_dates.txt` | one of these two | added or removed service dates |

Rows that are bad (unknown stop, unparsable time, times going backwards, unknown
route or service) are skipped with a warning on stderr. The rest of the network
still loads.

Blank times at intermediate stops are interpolated between the known times.
Times past midnight (e.g. `25:10:00`) are allowed.

## How it works

The planner uses the Connection Scan Algorithm (Dibbelt et al., 2013). It has
no preprocessing and does a single pass over the bus departures in time order,
starting at the departure time. It stops once no departure can improve the
best known arrival, or once the search window ends.

The result is exact: it gives the earliest possible arrival, under the
minimum change time, and it has been checked against an exhaustive search on
1,343 random small networks (`go test ./router`).

Connections are built per service day and cached, so repeat queries on the
same date are fast. Only days near recent queries are kept in memory.

Measured on a synthetic network with 20,000 stops and 30,000 trips of 25 stops
each: about 2 ms per query once the day is cached (`go test -bench . ./router`).
The first query on each date also builds that day's connections.

## Rules

- A change at a stop needs `-min-change` between the arrival and the next
  departure. Staying on the same bus needs no margin, and neither does the first
  bus taken from the origin.
- The journey that arrives earliest is returned. It may use more changes than
  another journey that arrives later.
- A bus must arrive by `departure + -max-travel` to be considered.

## Limits

- Changes happen only between buses at the same stop ID. Walking transfers
  between nearby but different stops (GTFS `transfers.txt`) are not used yet.
- `frequencies.txt` (headway-based trips) is not read. Such trips are not
  modelled.
- Times are seconds after midnight of the service day. Daylight-saving changes
  are not adjusted.
- Journeys are not checked for real-time delays or cancellations.
- Each query returns only the earliest-arrival journey, not a list of options.

## Tests

```sh
go test ./...
go test -bench . ./router
```

`testdata/city` is a small hand-made feed with interpolated times, a
midnight-crossing trip, a weekend service and a Christmas exception.
