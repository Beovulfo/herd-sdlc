# journey

Earliest arrival journey planner for bus networks. Go 1.22+, standard library only.

    go build -o journey .
    ./journey -feed example -from Airport -to Docks -time 07:55 -date 2026-12-01

Load once and ask many questions (recommended for large networks):

    ./journey -feed city.zip
    Airport ; Docks ; 07:55 ; 2026-12-01

| flag | default | meaning |
|---|---|---|
| `-feed` | | GTFS directory or zip |
| `-from`, `-to` | | stop id, or exact stop name (a station covers its platforms) |
| `-time`, `-date` | now, today | departure |
| `-change` | 3 | minimum minutes to change buses |
| `-days` | 1 | also use service days up to this many days after the date |

Exit status for a single query: 0 journey found, 1 no journey, 2 bad input.
In interactive mode the status does not reflect individual answers.

## Input (GTFS)

Required: `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`.
Used if present: `calendar.txt`, `calendar_dates.txt`, `frequencies.txt`, `transfers.txt`.
Without any calendar, every trip runs daily. Invalid trips (times going
backwards, unknown stops, and so on) are skipped with a warning.

## Rules

- The result arrives earliest; among equal arrivals it uses the fewest buses.
  It does not try to leave the start as late as possible.
- Changing buses takes at least `-change` minutes, or longer if `transfers.txt` says so.
- You can walk only between stops listed in `transfers.txt` or platforms of the
  same station, one such walk at a time. Walks are not guessed from coordinates.
  A walk with no `min_transfer_time` takes no time at the start or end of a
  journey, and the minimum change time between two buses.

## Not supported

- Staying on board when a vehicle continues as another trip (`block_id`,
  transfer types 4 and 5): it is treated as a normal change.
- Route or trip specific rows of `transfers.txt` (ignored with a warning).
- Daylight saving: on clock change nights, journeys that combine two service
  days can be off by an hour.
- Fares, real-time delays, and agencies in different time zones.

## Method

RAPTOR: round *k* finds the best arrivals using *k* buses. Trips are grouped by
stop sequence, and split so that no trip in a group overtakes another.

`go test ./...` compares the planner with a naive search on random timetables.
