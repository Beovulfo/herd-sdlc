# Bus journey planner

Finds the journey that arrives earliest between two stops, with the buses to take and where to change.
Python 3 standard library only.

## Usage

    python3 planner.py NETWORK --from STOP --to STOP --depart TIME [--min-change MINUTES]

- `--from` and `--to`: a stop id, or the exact stop name (if the name is unique).
- `--depart`: `H:MM`, `HH:MM` or `HH:MM:SS`. Hours may exceed 23 for after-midnight trips (`25:10`).
- `--min-change`: minimum minutes to change buses. Default 3. `0` is allowed.

Exit codes: `0` journey printed, `2` no journey possible, `1` bad input (one line on stderr).

Example output:

    Arrive C at 08:40
    Take R1 from A at 08:00 to B at 08:10
    Change at B
    Take R3 from B at 08:13 to C at 08:40

## Network file

One item per line. Lines starting with `#` and blank lines are ignored.

    stop <id> <name...>
    trip <route> <stop>@<time> <stop>@<time> ...

- Each `trip` line is one bus run, stops in order (at least two). Trips may share a route name.
- A stop time is `T` (the bus does not wait) or `ARR/DEP` (the bus waits at the stop from ARR to DEP).
- Times are `H:MM`, `HH:MM` or `HH:MM:SS`.
- A stop id given twice with different names is refused. Repeating an identical line is fine.
- A trip with an unknown stop or with times going backwards refuses the whole file.

## Method

Connection Scan: every bus leg is sorted by departure and scanned once per query.
A change needs the minimum change time, except when staying on the same bus and at the start stop.

## Limits

- One service day: no calendars. Times past 24:00 are allowed.
- No walking between stops.
- One change time for all stops.
- Frequencies are written as explicit trips (a 10-minute service is many `trip` lines).

## Tests

    python3 -m unittest discover -s tests -t .
