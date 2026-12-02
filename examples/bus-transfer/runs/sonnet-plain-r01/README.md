# busplanner

Finds the bus journey that arrives earliest, with the buses to take and where to
change. Go 1.22+, no other dependencies.

    go build -o busplanner .
    ./busplanner -data example -from Station -to Hospital -time 07:55 -date 2026-12-01

Without `-from`, `-to` and `-time` it loads the feed once and then answers one
`from;to;HH:MM` query per line. Use this for large networks.

| Flag | Meaning |
|---|---|
| `-data` | GTFS feed: a directory, or a `.zip` with the files at its top level |
| `-from`, `-to` | stop id or full stop name; ambiguous names list the candidate ids |
| `-time` | earliest departure, `HH:MM` |
| `-date` | `YYYY-MM-DD`, default today |
| `-change` | minimum minutes to change buses, default 3, at least 1 |

Exit status for a single query: 0 journey found, 1 no journey, 2 bad input.

## Input

[GTFS](https://gtfs.org/schedule/reference/):

* required: `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`
* used if present: `calendar.txt`, `calendar_dates.txt`, `frequencies.txt`
* without either calendar file, every trip runs every day

## Rules

* Earliest arrival; then fewest changes; then latest departure.
* Staying on a bus needs no change time. Stops sharing a `parent_station` count
  as one place.
* Buses from earlier service days still running past midnight are included, and
  the search continues to the end of the next day's service.
* Blank stop times are interpolated and, like inexact headway services, marked `~`.

## Not supported

* Walking between different stops, and `transfers.txt`. A journey that needs a
  walk, even across the street, is reported as not possible.
* Guaranteed stay-on-board links between trips (`block_id`): they count as a change.
* Daylight-saving transitions: times are taken as written.
* Booking-only pickups are treated as ordinary stops.

## How it works

A connection scan: one pass over all stop-to-stop hops in departure order. It
does not assume that buses of a route never overtake each other. The latest
departure is found by binary search with further passes.

`go test` compares the planner with a brute-force solver on random networks.
