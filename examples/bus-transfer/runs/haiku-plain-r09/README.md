# busplan

Earliest-arrival journey planner for city bus networks, reading standard
GTFS feeds. Given an origin, a destination and a departure time, it returns the
journey that arrives earliest: which buses to take, where to change, and how
long to wait at each change. If no journey exists, it says why.

Written in Go with only the standard library.

## Usage

```sh
go build -o busplan ./cmd/busplan

./busplan -gtfs feed.zip -from "Central Station" -to "Hospital" \
          -date 2026-12-01 -depart 08:00 -transfer 3m
```

- `-gtfs` is a GTFS directory or `.zip`.
- `-from` / `-to` take a stop name (case-insensitive; every stop with that name
  is used) or a `stop_id`.
- `-depart` is the earliest departure, `HH:MM` or `HH:MM:SS`. Hours above 23
  are allowed, so `25:10` means 01:10 the next morning on the service day.
- `-transfer` is the minimum time needed to change buses (default 3 minutes).
- `-json` prints the journey as JSON.

Exit codes: `0` journey found, `1` no journey possible, `2` bad input or feed.

Example output (from `testdata/sample`):

```
Central Station on 2026-12-01: leave Central Station at 08:00, arrive Hospital at 08:35 (35 min)
  1. Bus 1 toward University: Central Station 08:00 -> Market Square 08:12 (1 stop(s))
     change at Market Square, wait 8 min
  2. Bus 7 toward Hospital: Market Square 08:20 -> Hospital 08:35 (1 stop(s))
2 bus ride(s), 1 change(s)
```

When nothing is possible, the message says which case applies:

- The stops are not linked by any service that day, even with unlimited
  waiting: `no bus services link these stops that day...`
- They are linked, but no bus leaves at or after the requested time. The
  message gives the earliest journey of the day: `...The earliest journey that
  day leaves at 09:00 and arrives at 09:40.`

## Go API

```go
net, err := busplan.Load("feed.zip")          // once; the feed stays in memory
j, err := net.Plan(busplan.Query{
    From: "Central Station", To: "Hospital",
    Date: "2026-12-01", Depart: "08:00",
    Transfer: 3 * time.Minute,                  // zero means 3 minutes
})
var nj *busplan.NoJourneyError
if errors.As(err, &nj) { /* nj.Message explains why */ }
```

`Plan` is safe for concurrent use.

## How it works

- **Feed loading.** Reads `stops`, `routes`, `trips`, `stop_times`,
  `calendar`, `calendar_dates` and `transfers`. Malformed rows and references
  to unknown stops or trips fail the load with the file and line.
  Missing arrival or departure times at intermediate stops are interpolated.
- **Service days.** For the requested date, the planner uses trips running
  that day, plus trips running the day before with times of 24:00 or more.
- **Algorithm.** The Connection Scan Algorithm: all connections of the day are
  stored sorted by departure time. A query binary-searches the departure time
  and scans forward once, stopping as soon as no later connection can arrive
  earlier. This needs no precomputation beyond building the day's connection
  list, which is cached for the last date queried.
- **Change time.** After getting off at a stop, the next bus must leave at
  least the change time later: the `-transfer` value, or the longer same-stop
  `min_transfer_time` from `transfers.txt`.
- **Walking.** Transfers listed in `transfers.txt` are used as walks between
  stops. Walks are not chained, so two walks in a row are not planned.

## Limits

- One service date per query. Trips that run after midnight are only included
  if they belong to the requested date's or the previous day's service.
- Only the earliest arrival is optimised. Among equally early journeys, which
  one is returned is not defined (there is no fewest-changes tie-break).
- `frequencies.txt` (headway-based trips) and real-time updates are not read.
- No walking is planned between stops that are not listed in `transfers.txt`.

## Tests

```sh
go test ./...
go test -run xxx -bench PlanLarge   # ~3000 stops, ~500k connections per day
```

`planner_test.go` has hand-checked scenarios: direct rides, change time
enforced, footpath transfers, after-midnight runs, interpolated stops, and the
"not possible" messages. `synthetic_test.go` plans random queries on a
generated network and checks each journey (contiguous legs, change time
respected, arrival never earlier for a later departure). It also checks every
"not linked" answer against a plain graph search.
