# busplan: journey planner for bus networks

Finds the journey that reaches a destination earliest, with the buses to take and
where to change. Any network size; the search reads each bus ride once.

## Feed

One JSON file:

```json
{"stops": [{"id": "A", "name": "Alpha"}, {"id": "B", "name": "Beta"}],
 "routes": [{"id": "R1", "stops": ["A", "B"],
             "trips": [["08:00", "08:10"], [["08:20", "08:21"], "08:30"]]}]}
```

- Each trip gives one time per stop of its route: `"HH:MM"`, `"HH:MM:SS"`, or
  `[arrive, depart]` when the bus waits there.
- Times are on one service day. Hours may exceed 23 (`"25:10"`); there is no wrap to the next day.
- A feed with any broken stop, route or trip is refused as a whole.

## Use

```
python3 -m busplan FEED.json --from A --to D --depart 08:00 [--min-change 3] [--json]
```

- `--from` and `--to` take a stop id, or a stop name that is unique in the feed.
- `--depart` takes `H:MM`, `HH:MM` or `HH:MM:SS`.
- `--min-change` is minutes needed to change buses (default 3). Changes happen at the same stop only.

Output:

```
Arrive D 08:40:00
Leg 1: R1 A 08:00:00 -> B 08:10:00
Change at B
Leg 2: R2 B 08:13:00 -> D 08:40:00
```

Exit codes: `0` journey printed; `1` no journey possible (message on stderr); `2` bad input (one `error:` line on stderr).

## Tests

```
python3 -m unittest discover -s tests -t .
```

The tests check the planner against a separate brute-force search over random networks.

## Limits

- No walking between stops, no calendars or service days, no fares.
- Equal arrival times are not broken by fewest legs; the first journey the search finds wins.
