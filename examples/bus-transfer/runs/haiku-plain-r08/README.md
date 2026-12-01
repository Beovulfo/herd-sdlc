# journey: earliest-arrival bus journeys from a GTFS timetable

Given a start stop, a destination and a departure time, `journey` finds the
journey that arrives earliest. It lists the buses to take and the places to
change, and it says clearly when no journey is possible.

It reads standard GTFS, so it works with any network whose timetable is
published that way. It uses the Connection Scan Algorithm (CSA), which needs
no precomputation and only scans the timetable from the departure time up to the
best arrival found so far.

## Usage

```sh
go build -o journey ./cmd/journey

./journey -gtfs ./feed -from "Central Station" -to "Harbour" -depart 08:30 -date 2026-12-01
./journey -gtfs ./feed -from 1234 -to 5678 -depart 23:40 -min-change 5
./journey -gtfs ./feed -from A -to D -depart 08:00 -json
```

| Flag | Meaning | Default |
|---|---|---|
| `-gtfs` | GTFS feed directory | required |
| `-from`, `-to` | a `stop_id`, or an exact stop name (every stop with that name is used) | required |
| `-depart` | earliest departure, `HH:MM` or `HH:MM:SS` | required |
| `-date` | service date, `YYYY-MM-DD` | today |
| `-min-change` | minutes that must pass between getting off one bus and boarding the next | 3 |
| `-max-walk` | metres of straight-line distance allowed for a walking transfer between stops; negative disables walking | 400 |
| `-json` | print the journey as JSON (times in seconds after midnight) | off |

Exit status: 0 for a journey, 3 for "no journey possible", 1 for input or
feed errors.

Example output:

```
Depart 08:00, arrive 08:33 (33 min, 1 change)
  1. Bus 1 towards Gamma
       08:00 Alpha -> 08:20 Gamma (2 stops)
  2. Bus 2 towards Delta (waits 5 min)
       08:25 Gamma -> 08:33 Delta (1 stop)
```

## Input

Required files: `stops.txt`, `trips.txt`, `stop_times.txt`.
Optional: `routes.txt`, `calendar.txt`, `calendar_dates.txt` (at least one
calendar file is required), `frequencies.txt`.

- Times may exceed 24:00:00, as GTFS allows for trips after midnight.
- `frequencies.txt` headway trips are expanded into individual runs.
- Trips with missing, unordered or reversed times, or fewer than two stops, are
  skipped and counted in the load summary, which goes to stderr.

## Rules

- **Change time.** After getting off a bus you need at least `-min-change`
  minutes before the next bus leaves. Walking to another stop counts toward
  that time and is added after it. Staying on the same bus needs no change.
- **Walking.** Walking links join every pair of stops at most `-max-walk`
  metres apart and are timed at 1.3 m/s. Walking is one hop: the planner does
  not chain walks, so a journey never walks two links in a row. A walk can start
  at the origin, after getting off a bus, or as the last leg to the destination.
- **Service days.** A journey uses buses of the service day of `-date`, plus the
  after-midnight tail of the day before (for example a 24:30 run). Buses of the
  following service day are not used. So a query that finds nothing on that day
  reports that, rather than returning tomorrow's first bus.
- **Earliest arrival.** The journey with the earliest arrival time wins. Among
  journeys with the same arrival time, the first one found is returned, which
  is usually the earliest boarding.

## Not possible

When no journey exists, the message says which of these applies:

- the date is outside the feed's calendar;
- no bus runs on the date;
- origin and destination are in separate parts of the network, at any time;
- the last bus from the origin left before the departure time;
- a journey exists only if the change time is shorter than `-min-change`; the
  message gives the arrival time that would be possible with a shorter change;
- buses leave the origin but none reach the destination after the departure time.

Unknown stop names get suggestions ("Did you mean ...?").

## Design

- `planner/gtfs.go`: GTFS loading into flat arrays (one connection per hop,
  sorted by departure time). Each service becomes a bitset over the feed's
  date range, so "runs on this day" is a single bit test.
- `planner/geo.go`: walking links from a grid index (linear in the number of
  stops, not quadratic).
- `planner/search.go`: the CSA search. It keeps, for each stop, the earliest
  time a bus can be boarded there, and checks every alighting for the
  destination. The journey is rebuilt from parent links.
- `planner/query.go`: stop resolution, the query, and diagnosis of failures.
- `planner/format.go`: the journey type and its text rendering.

Each query allocates arrays sized by the number of stops and runs. A query
never changes the network, so queries can run concurrently.

## Performance

Measured on this machine (Apple Silicon, Go 1.22):

- A generated city of 3,600 stops, 13,080 runs and 784,800 stop times
  (772,000 connections) loads in about 0.47 s.
- A query on that network takes about 0.65 ms on average (`BenchmarkGridQuery`).

Loading time and memory grow linearly with the number of stop times. For much
larger feeds, expect load time in proportion to that: roughly half a second per
million stop times on this machine. This is an extrapolation from the benchmark,
not a measured result.

Query time depends on how much of the timetable lies between the departure time
and the arrival found, not on the size of the whole network.

## Limitations

- Static timetables only. Real-time delays, cancellations and disruptions are
  not used.
- Walking uses straight-line distance, not the street network. It can overstate
  or understate real walking times.
- A stop name that matches several stops uses all of them as origins or
  destinations.
- Stops with `location_type` other than plain stops are used as ordinary stops.
- Fares, accessibility and bicycle rules are not modelled.
- Journeys depart on the service day of `-date` or the after-midnight tail of the day before (see Rules).

## Tests

```sh
go test ./...
go test ./planner -run xxx -bench BenchmarkGridQuery -benchmem
```

- `TestMinChangeBoundary`, `TestWalkingTransferCountsWalkTime`,
  `TestAfterMidnightService`, `TestFrequencyBasedTrip`, and the error tests
  cover each rule and each message above.
- `TestMatchesReference` builds 300 random timetables (after-midnight times,
  repeated stop names, two services, irregular calendar dates, walking) and
  runs 15 random queries on each. Every answer is compared with a slow
  fixpoint reference that applies the same rules. Each journey is also checked
  for consistency: legs are in time order, and every change leaves the
  required time.
