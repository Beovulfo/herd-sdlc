# Bus journey planner

Finds the earliest-arriving journey between two stops, and among equally early
ones the journey with the fewest buses. Go 1.22+, no other dependencies.

    go build -o journey .
    ./journey -data testdata/sample -from Airport -to Docks -at 07:55 -date 2026-12-01
    ./journey -data city.zip -i        # load once; then lines: FROM, TO, HH:MM[, YYYY-MM-DD]
    go test ./...

Options: `-change N` minimum minutes to change buses (default 3), `-date` (default today).
Exit status: 0 found, 1 no journey possible, 2 bad input.

## Input: GTFS (folder or .zip)

Required: `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`.
Used if present: `calendar.txt`, `calendar_dates.txt` (without both, every trip runs
daily), `frequencies.txt`, `transfers.txt` (walks between stops, longer or forbidden
changes). `testdata/sample` is a minimal example.

## Rules

- A change needs at least `-change` minutes, or longer if `transfers.txt` says so.
  Staying on the same bus needs none.
- Platforms sharing a `parent_station` are connected. Other stops are connected only
  if listed in `transfers.txt`; nearby stops are not guessed from coordinates.
- Walking to the first bus or from the last takes the listed walk time, with no
  change minimum.
- The search uses services of the travel date (including the previous days' trips
  still running past midnight) and of the following day.
- A stop is given by id, or by exact name. Same-named stops within 150 m (or in one
  station) count as one place; otherwise you are asked to pick an id.

## Limits

- The departure from the start is not optimised: another journey may leave later and
  arrive at the same time with the same number of buses.
- Trip- or route-specific and in-seat rules in `transfers.txt` are ignored (with a
  warning); `block_id` stay-on-board continuations count as a change.
- Scheduled times only: no live delays, no daylight-saving or time-zone handling.
