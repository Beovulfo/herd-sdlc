# Bus journey planner

Finds the earliest-arriving bus journey between two stops (fewest buses among
equal arrivals). Go 1.21+, no dependencies.

    go build -o journey .
    ./journey -gtfs example -from Airport -to "Elm Park" -at 08:00 -date 2026-12-01

## Options

| flag      | meaning                                              | default |
|-----------|------------------------------------------------------|---------|
| `-gtfs`   | GTFS timetable, as a folder or `.zip`                | required |
| `-from`, `-to` | stop id or exact stop name (a station means any of its platforms) | |
| `-at`     | earliest departure, `HH:MM`                          | |
| `-date`   | travel date, `YYYY-MM-DD`                            | today |
| `-change` | minimum minutes to change buses                      | 3 |
| `-days`   | days of timetable to search, counting the travel date | 2 |

To load once and answer many queries, leave out `-from/-to/-at` and send one
`from,to,HH:MM[,YYYY-MM-DD]` per line on standard input.

Exit status (single query): `0` journey found, `2` no journey possible, `1` bad input.

## Input

[GTFS](https://gtfs.org/schedule/reference/). Required: `stops.txt`,
`routes.txt`, `trips.txt`, `stop_times.txt`. Used if present: `calendar.txt`,
`calendar_dates.txt` (with neither, every trip runs daily), `frequencies.txt`,
`transfers.txt`.

## Rules

- Changing buses needs at least `-change` minutes. A larger `min_transfer_time`
  in `transfers.txt` wins. No wait is needed before the first bus, and staying
  on a bus is not a change.
- You can walk between platforms of one station (`parent_station`) and between
  stops linked in `transfers.txt`. At most one such walk between two buses.
  Nearby stops are **not** linked just because they are close.
- Times after 24:00, including trips from the previous day still running, are
  handled. Overtaking buses, loops and untimed stops are too (untimed stops are
  spaced evenly between timed ones).
- `pickup_type` / `drop_off_type` 1 (not allowed) is respected; other values
  (e.g. "phone ahead") are treated as normal stops.

## Not handled

- Route- or trip-specific transfer rules and in-seat transfers (ignored, with a
  warning). `block_id` is not read, so a bus continuing as another route counts
  as a change.
- Daylight-saving changes between consecutive service days, and time zones.
- Real-time delays, fares, and alternative journeys.

## Tests

    go test ./...                    # includes comparison with a brute-force solver
    go test -run Large -v            # timing on a 22,500-stop synthetic city
