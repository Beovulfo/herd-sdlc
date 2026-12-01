# busplanner

Finds the bus journey that **arrives earliest**, with the buses to take and where to change.

## Use

    go build
    ./busplanner -data example -from "Central Station" -to Airport -at 07:55

    Arrive 08:46 (1 change)
      08:00  board bus 1 towards University at Central Station [CEN]
      08:07  get off at Market Square [MKT]
      change at Market Square [MKT]: 18 min
      08:25  board bus 2 towards Airport at Market Square [MKT]
      08:46  get off at Airport [AIR]

| flag | meaning |
|---|---|
| `-data` | GTFS directory or `.zip` |
| `-from`, `-to` | stop ID, or exact stop name |
| `-at` | departure time, `HH:MM` (before 24:00) |
| `-date` | travel date `YYYY-MM-DD` (default: today) |
| `-min-change` | minutes needed to change buses (default 3) |

Leave out `-from`, `-to` and `-at` to load the network once and type many
questions, one per line, as `from;to;HH:MM`.

Exit code (single question): `0` journey found, `1` no journey, `2` bad input or data.

## Data

[GTFS](https://gtfs.org/schedule/reference/), the usual format for transit timetables:

- required: `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`
- used if present: `calendar.txt`, `calendar_dates.txt`, `frequencies.txt`
  (without either calendar file, every trip runs every day)

Blank intermediate stop times are estimated. `pickup_type`/`drop_off_type` of 1
are respected. Timetables that go backwards in time are rejected with an error.

## Rules and limits

- Among journeys arriving at the same earliest time, one with the fewest buses is
  chosen. It is not necessarily the one that leaves latest.
- Changes happen only at the same stop: **no walking between stops**, and
  `transfers.txt` is ignored.
- Staying on a bus needs no change time. A vehicle that continues as another trip
  (`block_id`) counts as a change.
- The search covers the travel date and the following day, plus the previous
  day's buses still running after midnight.
- Times are timetable times; clock changes for daylight saving and live delays
  are not handled.

## How it works

The search runs in rounds: everything reachable with 1 bus, then 2, and so on
(a trip-based variant of RAPTOR). Each departure is boarded at most once and
each trip segment scanned at most once per query. It makes no assumption that
buses keep their order, so overtaking, loops and zero-minute hops are fine.

## Test

    go test ./...
