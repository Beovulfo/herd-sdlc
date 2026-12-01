# Bus journey planner

Finds the journey that arrives earliest from a start stop to a destination, for a departure time.
It prints the buses to take and where to change. A change needs at least 3 minutes.

## Input

Either a folder of GTFS-style CSV tables, or one bundle file.

Folder (`--feed DIR`): `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`, and optional `calendar.txt`.
Each file has a header row; column order is free and extra columns are ignored.

Bundle file: the same tables as `[stops]`, `[routes]`, `[trips]`, `[stop_times]`, `[calendar]` sections,
each a CSV with a header row, plus a `[query]` section with `key,value` rows: `from`, `to`, `depart`, and optional `date`.

## Usage

```
python3 -m planner BUNDLE_FILE
python3 -m planner --feed DIR --from STOP --to STOP --depart TIME [--date YYYY-MM-DD]
```

- `--from` and `--to` take a `stop_id`, or an exact case-insensitive `stop_name`. A name shared by two stops is refused; use the id.
- `--depart` takes `08:30`, `08:30:00`, `8:30am`. Hours past 24 are allowed (`25:10` is 01:10 the next day).
- `--date` selects the service day when `calendar.txt` is present.

## Output

```
ARRIVE 09:30:00
LEG route=R1 trip=T1 board=A@08:05:00 alight=B@08:30:00
CHANGE stop=B arrive=08:30:00 depart=08:40:00
LEG route=R2 trip=T3 board=B@08:40:00 alight=D@09:30:00
```

One `LEG` is one continuous ride on one trip. A `CHANGE` sits between two legs.

## Exit codes

- `0`: journey printed.
- `1`: bad input. One `error:` line on stderr.
- `3`: no journey (unreachable, too late, change under 3 minutes, or no service on the date). One `no journey from ... departing ...` line on stderr.

## Method

Earliest-arrival Dijkstra over "ready at stop" events. Each stop is expanded once, at its earliest ready time.
Work is bounded by the number of stop_times, so large feeds stay fast.

## Tests

```
python3 -m unittest discover -s tests -t .
```

The tests compare results with an independent brute-force search on seeded random networks,
re-check every printed leg against the timetable, and time a 5,000-stop, 40,000-trip, 800,000-stop_time feed.

## Not covered

Walking between different stops, `frequencies.txt`, `calendar_dates.txt`, journeys over more than one service day,
and fewest-changes preference among equal-arrival journeys.
