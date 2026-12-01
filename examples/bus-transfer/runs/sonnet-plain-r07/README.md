# Bus journey planner

Finds the journey that arrives earliest (ties: fewest buses, then leaving as late
as possible), with the buses to take and where to change. Needs Go 1.22+, no
other dependencies.

    go build -o journey .
    ./journey -data testdata/example -from Airport -to Harbour -date 2026-12-01 -time 08:00

Loading is the slow part, so for many queries load once and pipe them in:

    echo 'Airport;Harbour;2026-12-01;08:00' | ./journey -data testdata/example

| option | meaning | default |
|---|---|---|
| `-data` | GTFS folder or .zip | required |
| `-from`, `-to` | stop id, station id, or exact stop name | |
| `-date`, `-time` | earliest departure, local time of the network | today, required |
| `-min-change` | minutes needed to change buses | 3 |
| `-walk` | also allow walking between stops up to this many metres | 0 (off) |
| `-days` | give up if arrival would be later than this many days | 2 |

Exit code (single query): 0 journey found, 1 no journey possible (with the
reason), 2 bad input.

## Input: GTFS

`stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`, and `calendar.txt`
and/or `calendar_dates.txt`. Used if present: `agency.txt` (time zone),
`transfers.txt`, `frequencies.txt`.

Handled: times past 24:00, buses overtaking each other, loop routes, blank
intermediate times (spread evenly), no-pickup / no-drop-off stops, holiday
exceptions, clock changes. Broken trips are skipped with a warning.

## Rules and limits

- Walking: always possible between platforms of one `parent_station` and where
  `transfers.txt` says so. Other stops, such as two sides of a street with
  separate ids, are linked only with `-walk` (straight-line distance estimate,
  not real streets). Walks are never chained between two buses.
- A walking change takes at least `-min-change`, or the walk time if longer.
- Staying on a vehicle that continues as another trip counts as a change.
- Route- or trip-specific rows in `transfers.txt` are ignored (with a warning).
- Headway-based `frequencies.txt` trips are treated as exact departures.
- Timetables only: no live delays.

## Tests

    go test ./...                 # compares with a brute-force solver
    BIG=1 go test -run Big -v     # 25,600 stops, 7.5 million stop times
