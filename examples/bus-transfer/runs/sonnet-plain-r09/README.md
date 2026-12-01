# Bus journey planner

Finds the journey that arrives earliest between two stops, with the buses to
take and where to change. Among journeys arriving at the same time it picks the
one with the fewest buses.

    go build -o planner .
    ./planner -data example -from Airport -to University -date 2026-12-01 -time 07:55

Without `-from`/`-to` it loads the timetable once and answers one query per input
line (`from;to;YYYY-MM-DD;HH:MM`). Use this for large networks.

| Option | Default | Meaning |
|---|---|---|
| `-data` | | GTFS directory or `.zip` |
| `-from`, `-to` | | stop id or name (a station covers its platforms) |
| `-date`, `-time` | now | when you can leave |
| `-min-change` | `3m` | shortest time to change buses (at least `1s`) |
| `-horizon` | `24h` | latest arrival, counted from departure (at most `336h`) |
| `-walk-radius` | `0` (off) | also allow changes between stops this many metres apart |
| `-walk-speed` | `1.0` | m/s, for those walks |

Exit code: `0` journey found, `1` no journey (the reason is printed), `2` bad
input.

## Input

[GTFS](https://gtfs.org/schedule/reference/): `stops.txt`, `routes.txt`,
`trips.txt`, `stop_times.txt`, plus `calendar.txt` and/or `calendar_dates.txt`.
Optional: `transfers.txt`, `frequencies.txt`.

Handled: times past 24:00, loops, buses overtaking each other, no-pickup and
no-drop-off stops, blank intermediate times (estimated), frequency-based trips,
stations with several platforms. Inconsistent data is rejected with a message.

## Limits

- Changes on foot happen only between platforms of one station, pairs listed in
  `transfers.txt`, and (if enabled) stops within `-walk-radius`. That radius is a
  straight line and knows nothing about rivers or fences. Walks are not chained.
- Transfer rules tied to particular routes or trips, and stay-on-board rules
  (`transfer_type` 4/5, `block_id`), are ignored: staying on a vehicle that
  becomes another trip is treated as a change.
- Times are treated as local clock time. Journeys spanning a daylight-saving
  switch can be off by an hour.
- No live delays, fares or address-to-address search.

## How it works

A Connection Scan (`plan.go`): every hop between two stops is examined once in
departure order, so query time grows linearly with the size of the timetable.
`go test ./...` compares it with a brute-force search on random timetables.

Measured on generated grid networks (one machine, 200 random queries):

| Stops | Trips | Hops | Load | Memory | Median query | Slowest |
|---|---|---|---|---|---|---|
| 2,500 | 24,000 | 1.2 million | 0.6 s | 60 MB | 0.8 ms | 2.3 ms |
| 22,500 | 72,000 | 10.7 million | 5.5 s | 530 MB | 17 ms | 75 ms |

Memory is the Go heap after loading; peak use while loading is higher.
