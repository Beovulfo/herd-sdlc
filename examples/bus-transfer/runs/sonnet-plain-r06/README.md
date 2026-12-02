# busplanner

Finds the bus journey that arrives earliest, and says which buses to take and
where to change. Needs Go 1.21 or newer; no other dependencies.

    go build -o busplanner .
    ./busplanner -feed example -from CEN -to AIR -time 08:00 -date 2026-12-01

| flag | meaning |
|---|---|
| `-feed` | GTFS folder or `.zip` |
| `-from`, `-to` | stop_id, stop name or station name |
| `-time` | earliest departure `HH:MM` (default: now) |
| `-date` | `YYYY-MM-DD` (default: today) |
| `-change` | minimum minutes to change buses (default 3) |

Exit status: 0 journey found, 1 no journey possible, 2 error.

Loading a big feed takes seconds, so to ask many questions, leave out `-from`
and `-to` and give one query per line (the feed is loaded once):

    printf 'CEN;AIR;08:00\nCEN;UNI;08:15\n' | ./busplanner -feed example -date 2026-12-01

## Input

Standard [GTFS](https://gtfs.org/schedule/reference/).

- Required: `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`.
- Used if present: `calendar.txt`, `calendar_dates.txt` (without both, every
  trip runs daily), `frequencies.txt`, `transfers.txt`.
- Handled: times past 24:00, overtaking buses, loop routes, untimed
  intermediate stops, `pickup_type`/`drop_off_type` equal to 1.
- Trips with broken data are skipped, with a warning.

## Rules

- Earliest arrival first; among equals, the fewest buses. No limit on changes.
- Changing takes at least `-change` minutes, or longer if `transfers.txt` says so.
- You can change between different stops only if they share a `parent_station`
  or `transfers.txt` lists them. Walks are not guessed from coordinates.
- Services up to the end of the day after the travel date are searched.

## Limitations

- It does not look for the *latest* departure that still arrives at that time,
  so a journey may include more waiting than necessary.
- Route- or trip-specific transfer rules and in-seat transfers (`block_id`,
  transfer types 4 and 5) are ignored: a bus continuing as another trip counts
  as a change.
- `pickup_type`/`drop_off_type` 2 and 3 (arrange with operator) are treated as
  normal stops.
- Daylight-saving transitions are not adjusted for.
- Stop times are held in memory; all trips are reloaded on each start.

## Code and tests

`gtfs.go` reads the feed, `network.go` groups trips, `search.go` is the RAPTOR
search, `main.go` is the command line.

    go test ./...                                   # includes a brute-force comparison
    go run ./tools/gen -side 200 -out /path/empty   # synthetic city, 40,000 stops
    FEED=/path/empty go test -run Speed -v .        # load and query timings
