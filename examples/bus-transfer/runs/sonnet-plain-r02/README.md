# Bus journey planner

Finds the journey that arrives earliest (and, among those, uses the fewest
buses) from a [GTFS](https://gtfs.org/schedule/reference/) timetable.
Go 1.22+, no dependencies.

    go build
    ./busplanner -feed sample -from "Central Station" -to Airport -at 08:00

`-feed` takes a GTFS folder or `.zip`. `-from` and `-to` take a stop id or a
name (part of a name is enough if only one stop matches).

| Option | Default | Meaning |
|---|---|---|
| `-date YYYY-MM-DD` | today | departure date (decides which services run) |
| `-change N` | 3 | minimum minutes to change buses |
| `-walk M` | 0 (off) | also allow walks between stops up to M metres apart |
| `-days-ahead N` | 1 | how many following days to search before giving up |

Exit code: 0 journey found, 1 no journey possible, 2 bad input.

To answer many questions with one load, leave out `-from`, `-to` and `-at`,
then type one query per line: `from | to | HH:MM [| YYYY-MM-DD]`.

## Input

Required: `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`, and
`calendar.txt` and/or `calendar_dates.txt`.
Used if present: `transfers.txt`, `frequencies.txt`.

## Rules and limits

- Changing at a stop needs `-change` minutes, or longer if `transfers.txt` says so.
- Walking between different stops happens only between platforms of a station,
  where `transfers.txt` lists it, or with `-walk` (straight-line distance at
  1.1 m/s, ignoring roads and barriers). One walk at a time, never chained.
  Between two buses a walk counts as at least `-change` minutes.
- Route- or trip-specific transfer rules are ignored (with a warning).
- Staying on board when a vehicle switches route (`block_id`) counts as a normal change.
- Blank stop times are estimated by even spacing. Frequency-based services are
  treated as exact departures.
- "On request" pickup and drop-off are treated as normal stops.
- Times are timetable times; clock changes between service days are not adjusted.
- Timetables only: no live delays.

## How it works

RAPTOR: round *k* finds the earliest arrivals using *k* buses. Trips that
overtake each other are separated at load time, and each service day is tracked
separately, so overnight and overtaking trips are handled exactly.

## Tests

    go test ./...                              # includes random networks checked against brute force
    go test -run XXX -bench . -benchtime 200x -v   # 10 million stop times
