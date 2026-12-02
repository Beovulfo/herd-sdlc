# busplanner

Earliest-arrival journey planner for city bus networks, working on GTFS timetables
(the standard text-file format used for public transport).

Given a start stop, a destination and a departure time, it finds the journey that
arrives earliest, listing the buses to take and where to change. It states clearly
when no journey is possible, and why.

## Usage

```sh
go build -o bin/planner ./cmd/planner

# find stop names
bin/planner -feed ./gtfs -find "central"

# plan a journey (departure on 2026-12-01, local time of the feed)
bin/planner -feed ./gtfs -from "Central Station" -to "Hospital" -depart 08:30 -date 2026-12-01

# stricter or looser changes, longer search window, JSON output
bin/planner -feed ./gtfs -from 1234 -to 5678 -depart "2026-12-01 23:10" -min-change 5m -window 12h -json
```

Exit status: 0 journey found, 2 no journey possible, 1 input error.

Origin and destination are a `stop_id` or a stop name (case-insensitive). When several
stops share a name, all of them count as origin or destination.

## Rules

- You board no earlier than the departure time.
- Changing buses needs at least `-min-change` (default 3 minutes) between getting off one bus and boarding the next. Staying on the same bus needs nothing.
- Boarding at the origin needs no change time.
- The search window (`-window`, default 24h) bounds the departure of the last bus you may board.

## Input

A GTFS feed directory:

| file | use |
|---|---|
| `routes.txt`, `stops.txt`, `trips.txt`, `stop_times.txt` | required |
| `agency.txt` | time zone (`agency_timezone`); UTC if missing |
| `calendar.txt`, `calendar_dates.txt` | which days each service runs |
| `frequencies.txt` | headway-based service |

Covered: trips past midnight (times of 24:00 or more), missing intermediate times
(interpolated by stop count), per-day exceptions, frequency-based service.
Data problems are reported as warnings and the affected trips are skipped.

Not modelled: walking between different stops (for example, the two sides of a
street). A change happens at one stop only: getting off at one stop and boarding at
another, even one with the same name, is not a change. `transfers.txt` is ignored.

## How it works

`internal/gtfs` loads the feed into flat int32 arrays. `internal/timetable` builds,
per service day and lazily, a list of elementary connections (one vehicle hop between
two consecutive stops), sorted by departure with a radix sort. `internal/planner` runs
the Connection Scan Algorithm over the days touched by the search window. The scan
stops as soon as departures reach the best arrival found.

When no journey exists the message says which case applies: the stops are in separate
parts of the network, the only connections need a change shorter than the minimum, no
bus leaves the origin in the window, or buses leave but none gets there in time.

## Tests and benchmarks

```sh
go test ./...

# synthetic city: 10,000 stops, 4.7M stop times
go run ./cmd/gtfsgen -dir ./big -grid 100 -routes 100 -headway 10
GTFS_DIR=./big GTFS_FROM="Street 1/0" GTFS_TO="Street 98/97" \
  go test ./internal/planner -run xxx -bench Large
```

The randomized test compares the planner with an independent brute-force search on 200
random networks.
