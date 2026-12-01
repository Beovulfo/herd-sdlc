# Evidence: journey-planner

Goal: Journey planner for city buses: earliest-arrival journey with buses and changes, min change time, fast on big networks, clear no-journey result
Run at 2026-11-30T22:36:51Z on commit 8a7aee5de0ec
Result: 7 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 7 of 7 checks failed before the work
Elapsed: 10m 44s from herd init to this verify; first verify at 1m 36s (wall clock, includes any waiting on the human)
Test budget: Tested: CLI `python3 planner.py NETWORK.json START DEST TIME [--json] [--min-change MIN]` against an independent brute-force oracle on random networks of several shapes (line, grid, star, loops, disconnected, empty routes, past-midnight times), boundary cases for the 3-minute change rule, a 5000-stop 600-route generated network with a wall-clock limit, and each refusal path. Not tested: real city data, walking transfers, calendars or days of week, fares, memory limits, networks over about 1M stop-times, concurrent use.
Known limits: Single service day: times may pass 24:00 (e.g. 25:10) but there are no calendars or next-day trips. Walking between different stops is not modelled; a change happens at one stop. Ties on arrival time are broken by fewer changes, not otherwise promised. Speed bound is for the stated generated size on a normal laptop.
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> one JSON file: stops [{id,name}], routes [{id, stops:[stop ids in order], trips:[{id, times:[one time per stop, or null where the trip skips it]}]}] (readings: the stops, the routes and their timetables; trips that skip some stops (null time) and times with seconds or past midnight such as 25:10; routes with no trips, stops on no route, a route that visits the same stop twice); a start stop, a destination -> two command-line arguments, each a stop id or a stop name (readings: a start stop, a destination; stops given by id; stops given by name (refused only if unknown or the name is shared by several stops)); a departure time -> one command-line argument: H:MM, HH:MM or HH:MM:SS, hours may exceed 23 (readings: a departure time; 08:00 and 8:00 and 08:00:00 are the same time; 25:30 meaning 01:30 after midnight on the same service day)
Adversarial pass: 6 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_errors`); collision passing (check `python3 -m unittest tests.test_collision`, refuses `python3 planner.py tests/fixtures/contradict.json A B 08:00`); one-bad-part passing (check `python3 -m unittest tests.test_one_bad_part`, refuses `python3 planner.py tests/fixtures/broken_route.json A B 08:00`); recount passing (check `python3 -m unittest tests.test_recount`); refusal passing (check `python3 -m unittest tests.test_refusal`); other-reading passing (check `python3 -m unittest tests.test_readings`, example `python3 planner.py {in} A C 08:00`)
Risk: medium

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (0.1 s) | human | `python3 -m unittest tests.test_generated` |
| C2 | passing (26.2 s) | human | `python3 -m unittest tests.test_scale` |
| C3 | passing (0.3 s) | human | `python3 -m unittest tests.test_journey` |
| C4 | passing (0.4 s) | human | `python3 -m unittest tests.test_change_time` |
| C5 | passing (0.4 s) | human | `python3 -m unittest tests.test_no_journey` |
| C6 | passing (2.4 s) | agent-proposed | `python3 -m unittest tests.test_errors` |
| C7 | passing (0.2 s) | agent-proposed | `python3 -m unittest tests.test_output` |

Coverage of human criteria (what each check proves and does not):
- C1: Proves arrival time and legs validity equal an independent brute-force oracle on several hundred random networks in 7 shapes incl. degenerate ones; does not prove real city data or networks beyond generated sizes.
- C2: Proves CLI wall time under 10 s (load plus query) on a generated 5000-stop 600-route 60-trip-per-route network with 20 queries sampled, each under 10 s; misses slower machines and larger networks.
- C3: Proves on hand-solved small networks the earliest arrival, route ids per leg, board and alight stops and time, and change stops in text and --json output; wrong if the oracle shares a misreading of the spec.
- C4: Proves 3 minutes (default) minimum: arrival+2:59 connection refused, +3:00 accepted, staying on the same trip needs no change time, --min-change raises it, and a lower value than 3 is refused; no walking transfers.
- C5: Proves unreachable, too-late, only-impossible-change and empty-network cases print 'No journey possible' with the stops and time and exit 3, distinct from bad-input exit 2; unknown stops are named in the error.

Caveats during the run: 0 found, 0 fixed, 1 open
- 1m 19s decision: Data format is one JSON file (stops, routes with ordered stops, trips with one time per stop, null = skipped); simplest documented format; override by editing ANSWERS.md and task.toml inputs
- 1m 19s decision: Min change 3 min default, --min-change must be >= 3; request says 'at least a few minutes'; override with a different floor in C4
- 1m 19s decision: Single service day, times may pass 24:00, no walking transfers, no calendars; request does not ask for them; override by adding criteria
- 1m 19s decision: Exit codes: 0 journey, 3 no journey possible, 2 bad input; so scripts tell 'not possible' from 'broken'; override in C5/C6
- 1m 20s decision: Risk stays medium (triage default); no human confirmation of criteria required
- 1m 34s tried: missing, unreadable, malformed JSON, wrong types, unknown stop id/name, ambiguous name, bad time, bad --min-change, missing args: one stderr line, exit 2, no traceback
- 1m 34s tried: two stops with the same name but different ids both served (id works, name refused as ambiguous), loop route visiting a stop twice, parallel trips with identical times; same stop id with different data refused
- 1m 34s tried: a broken route off the requested journey still fails the whole load (cannot tell it does not matter); a broken requested stop always fails
- 1m 34s tried: recompute arrival, leg times, change waits (>=3 min) and continuity from the printed text and --json with separate parsing code on generated and collision inputs
- 1m 35s tried: every No journey possible verdict on generated networks (and every stop/time refusal) confirmed by a plain brute-force search; nothing reachable is refused
- 1m 35s tried: stops by id and by name, times as 8:00/08:00/08:00:00/25:30, trips with null skips, routes with no trips, generated without project code; hand case tight-change
- 8m 39s decision: Connection scan: each trip segment scanned once in departure order; a trip is boarded at its first catchable stop and ridden free. Ready time at start is the departure time; elsewhere arrival plus min change. Ties broken by fewer changes per stop label.
- 8m 39s decision: Start equal to destination exits 0 with 'Already at destination'. Stops with no routes give no journey (exit 3). An unknown stop, including an empty stops list, is bad input (exit 2).
- 8m 39s decision: Identical duplicate stop entries are refused like contradictory ones. Departure in JSON and the Depart line use the first boarding time.
- 8m 39s open #1: Fewer changes is a tie-break per stop label, not a full search; arrival time is exact, change count among equal arrivals is not promised (ANSWERS known limit).
Note: 5 notes were logged within 5 s of each other, so their times show when they were written, not when found.

Example: `python3 planner.py {in} A C 08:00`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- tight-change: in 649430894c63, out 491f50ab3739

Hand case tight-change, input (first 20 lines):
```
{
  "stops": [
    {"id": "A", "name": "Alpha"},
    {"id": "B", "name": "Bravo"},
    {"id": "C", "name": "Charlie"},
    {"id": "D", "name": "Delta"}
  ],
  "routes": [
    {"id": "R1", "stops": ["A", "B"], "trips": [{"id": "t1", "times": ["08:00", "08:10"]}]},
    {"id": "R2", "stops": ["B", "C"], "trips": [
      {"id": "u1", "times": ["08:12", "08:30"]},
      {"id": "u2", "times": ["08:13", "08:35"]}
    ]},
    {"id": "R3", "stops": ["A", "C"], "trips": [{"id": "s1", "times": ["08:05", "09:00"]}]},
    {"id": "R4", "stops": ["D"], "trips": []}
  ]
}
```

Hand case tight-change, expected output (first 20 lines):
```
Depart A at 08:00
Take R1 from A at 08:00 to B at 08:10
Change at B (wait 3 min)
Take R2 from B at 08:13 to C at 08:35
Arrive C at 08:35
```
