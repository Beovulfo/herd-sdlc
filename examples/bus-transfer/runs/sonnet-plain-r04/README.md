# busplan

Finds the bus journey that **arrives earliest**, with the buses to take and where to change.
It reads a [GTFS](https://gtfs.org/schedule/reference/) timetable (folder or `.zip`),
the format most transit agencies publish. Needs Go 1.22+, no other dependencies.

    go build -o busplan .
    ./busplan -feed examples/city -from "Central Station" -to Airport -time 07:55 -date 2026-12-01

Loading a big network takes a few seconds, so to answer many questions load it once:

    ./busplan -feed city.zip -interactive
    CEN ; AIR ; 07:55 ; 2026-12-01

| Option | Default | Meaning |
|---|---|---|
| `-min-change` | 3 | minutes needed to change buses |
| `-walk` | 0 | also allow walking between stops up to this many metres apart |
| `-days-ahead` | 1 | how many days after the start date to keep looking |

Exit status: `0` journey found, `2` no journey possible (with the reason), `1` error.

## What counts as the best journey

1. Earliest arrival.
2. Then the fewest buses.
3. Then the latest departure.

This can include a long wait, even overnight, at a changing point if that is the
way to arrive earliest.

## Rules

- Changing needs at least `-min-change` minutes. `transfers.txt` can ask for more,
  or forbid a change.
- Walking happens between platforms of one station, along `transfers.txt` links, and,
  with `-walk`, between nearby stops (straight-line distance at 1.2 m/s).
  Two walks are never chained. Changing via a walk takes the walk or the minimum
  change time, whichever is longer.
- Supported: service calendars and exceptions, times past midnight, daylight saving,
  overtaking buses, loop routes, `frequencies.txt`, no-boarding / no-alighting stops,
  missing intermediate times (interpolated).

## Not supported

- Staying on board when a vehicle continues as another trip (`block_id`, transfer
  types 4/5). It is treated as a normal change, so some journeys may be missed or
  shown as slower than they are.
- Transfer rules specific to a route or trip (ignored, with a warning).
- On-demand zones, `pathways.txt`, fares, live delays.

## Code

`load.go` and `calendar.go` read the feed, `network.go` indexes it, `search.go` is
the search (RAPTOR), `main.go` is the command line. `go test ./...` runs the tests,
including a comparison with a brute-force solver on random networks.
