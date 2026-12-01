# Bus journey planner

Finds the journey that arrives earliest from a start stop to a destination, after a departure time.
Standard library only, Python 3.

## Run

    python3 planner.py network.json

Tests (from this folder):

    python3 -m unittest discover -s tests -t . -p "test_*.py"

## Input

One JSON file:

    {
      "min_transfer_min": 3,
      "stops": ["A", "B", "C"],
      "routes": [
        {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
        {"id": "R2", "stops": ["B", "C"],
         "frequency": {"first": "08:00", "last": "09:00", "every_min": 15, "offsets_min": [0, 6]}}
      ],
      "query": {"from": "A", "to": "C", "depart": "08:00"}
    }

- `stops`: stop ids, or objects `{"id": ..., "name": ...}`. Ids must be unique; a repeated id with the same data is accepted, with different data it is refused.
- `routes`: each route has `id`, `stops` (at least 2), and exactly one of:
  - `trips`: one list of times per bus run, one time per stop, never going backwards;
  - `frequency`: `first`, `last`, `every_min`, and `offsets_min` (minutes after the first stop, one per stop, never decreasing).
- `min_transfer_min`: optional, default 3. Time needed between getting off one bus and getting on another at the same stop.
- Times: `HH:MM`, `H:MM` or `HH:MM:SS`, on one service day. Hours may be 24 or more (`25:10` is 01:10 the next morning).

## Output

Exit 0, one line per step:

    depart 08:00 from A
    board R1 at A 08:00
    alight R1 at B 08:10
    board R2 at B 08:15
    alight R2 at C 08:25
    arrive C 08:25

Where to change: the stop where one `alight` line is followed by the next `board` line.

## Exit codes

- 0: journey printed on stdout.
- 1: no journey. One line on stderr starting `no journey:`. Also used for a stop in `query` that is not in the network (`no journey: unknown stop X`).
- 2: bad input. One line on stderr starting `error:`.

## Method

Connection scan. Every bus run is cut into connections (one stop to the next), sorted by departure time, and scanned once from the departure time. A bus is ridden without any change time; boarding a different bus at a stop needs the arrival plus the change time. The scan stops as soon as no later connection can arrive earlier.

## Limits

- One service day. No calendars, dates or service exceptions.
- Walking between different stops is not modelled. Only the change time at the same stop is.
- Earliest arrival only; the number of changes is not minimised.
- The speed claim is tested for one generated size (10000 stops, 800 routes, 600000 stop-times) on the test machine.
