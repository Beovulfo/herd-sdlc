# Evidence: journey-planner

Goal: Build a bus journey planner: earliest arrival with minimum change time, any network size
Run at 2026-11-30T22:24:52Z on commit 2843d215ca64
Result: 6 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 6 of 6 checks failed before the work
Elapsed: 6m 27s from herd init to this verify; first verify at 1m 18s (wall clock, includes any waiting on the human)
Test budget: Tested: CLI `python3 planner.py NETWORK --from S --to D --depart T [--min-change MIN]` (stdlib only) against an independent brute-force oracle on random networks of several shapes (line, star, grid, sparse/disconnected, overnight times >24:00); change-time boundary; no-journey and error exits; one scale run (5000 stops, 20000 trips) with a time limit. Not tested: real city data, networks above that size, memory use.
Known limits: Single service day (times may pass 24:00, no calendars); no walking between stops; one change time for all stops; timetables are explicit trips (a 10-minute frequency is written as many trips).
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> one text file: `stop <id> <name...>` lines and `trip <route> <stop>@<time> <stop>@<time> ...` lines (one bus run per trip line, stops in order, `#` comments, blank lines ignored; a stop time is `T` or `ARR/DEP`) (readings: the stops, the routes and their timetables; a stop time given as one time (bus does not wait) or as arrival/departure with a wait at the stop; several trips sharing one route name, each trip its own bus); a start stop, a destination -> --from and --to arguments: a stop id or the exact stop name (readings: a start stop, a destination; the stop given by its name (may contain spaces) instead of its id); a departure time -> --depart argument; also used for all times in the network file (readings: a departure time; H:MM without a leading zero; HH:MM:SS with seconds; hours past 24 for after-midnight trips (25:10))
Adversarial pass: 6 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_errors`); collision passing (check `python3 -m unittest tests.test_collision`, refuses `python3 planner.py .herd/tasks/journey-planner/owned/refuse/dup.txt --from A --to B --depart 08:00`); one-bad-part passing (check `python3 -m unittest tests.test_onebad`, refuses `python3 planner.py .herd/tasks/journey-planner/owned/refuse/badtrip.txt --from A --to B --depart 08:00`); recount passing (check `python3 -m unittest tests.test_recount`); refusal passing (check `python3 -m unittest tests.test_refusal`); other-reading passing (check `python3 -m unittest tests.test_readings`, example `python3 planner.py {in} --from A --to C --depart 08:00`)
Risk: medium

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (0.1 s) | human | `python3 -m unittest tests.test_oracle` |
| C2 | passing (0.1 s) | human | `python3 -m unittest tests.test_output` |
| C3 | passing (0.4 s) | human | `python3 -m unittest tests.test_change` |
| C4 | passing (1.2 s) | human | `python3 -m unittest tests.test_scale` |
| C5 | passing (0.3 s) | human | `python3 -m unittest tests.test_nojourney` |
| C6 | passing (0.2 s) | agent-proposed | `python3 -m unittest tests.test_cli_example` |

Coverage of human criteria (what each check proves and does not):
- C1: Compares arrival time with an independent brute-force oracle (exhaustive search over trips) on 300 random networks of 5 shapes incl. disconnected; not real-world data or large sizes.
- C2: Checks output lists each bus (route) with boarding and alighting stop and times, a `Change at` line between buses, and that the legs chain legally on the example and generated networks.
- C3: Default 3 min: a 2 min connection is refused and a 3 min one taken; --min-change 5 and 0 change the result; staying on the same bus needs no change time. Not per-stop change times.
- C4: Seeded random networks of several shapes agree with the oracle (also C1); scale run: 5000 stops, 20000 trips, ~300k stop times, whole CLI run under 10 s time limit, plus degenerate shapes (one stop, no trips, origin equals destination); not larger sizes.
- C5: Unreachable, too-late, too-short-change cases print `No journey possible` and exit 2; bad input exits 1 with one stderr message; speed covered by C4 time limit.

- 1m 10s decision: Input: one text file (stop/trip lines, stop time T or ARR/DEP, H:MM|HH:MM|HH:MM:SS, hours may pass 24). CLI: python3 planner.py NETWORK --from S --to D --depart T [--min-change MIN]; stops by id or exact name. Default change time 3 min, only between different trips. No journey: stdout 'No journey possible ...' exit 2; bad input: stderr, exit 1. Connection Scan. Files: planner.py, tests/test_*.py.
- 1m 10s decision: Contradictory input (same stop id with different names) is refused; a broken trip is refused, never skipped, because it could change an answer. See ANSWERS.md.
- 1m 10s tried: missing/unreadable/empty file, bad line, bad time, unknown stop in trip, unknown/ambiguous --from/--to, bad --depart, negative --min-change: one stderr message, exit 1, no traceback
- 1m 10s tried: two trips sharing a route name and identical times are both counted; same stop id with two names refused; two stops sharing a name: id lookup works, name lookup refused as ambiguous
- 1m 10s tried: a broken trip line (unknown stop, time going backwards) refuses the whole network, even when unrelated to the query; unreachable stops are not an error, only 'No journey'
- 1m 10s tried: recompute arrival time and each leg from the printed lines with separate parsing code on generated and collision networks: legs chain, change gaps >= min-change, times match the network file
- 1m 10s tried: every 'No journey possible' on generated networks confirmed by a plain brute-force reachability search, and every reachable pair is served
- 1m 17s tried: readings: stop by id vs name; time H:MM vs HH:MM vs HH:MM:SS vs 25:10; stop time T vs ARR/DEP; tests.test_readings generates each reading with code that calls no project code
- 6m 22s decision: Network file: plain text, stop/trip lines, stop time T or ARR/DEP; a line starting with # is a comment; a broken trip refuses the whole file; a stop id with two names is refused; reason: refusing is safer than skipping, since a skipped trip could change the answer; override: edit parse_network in planner.py
- 6m 22s decision: Algorithm: Connection Scan, stdlib only; ties give any journey with the earliest arrival, output is deterministic; reason: meets the earliest-arrival criterion; override: none needed

Example: `python3 planner.py {in} --from A --to C --depart 08:00`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- hand: in eccdeeca8901, out 4e4e10a8b379

Hand case hand, input (first 20 lines):
```
# stops
stop A Alpha
stop B Beta
stop C Gamma
stop D Delta
# trips
trip R1 A@08:00 B@08:10
trip R2 B@08:12 C@08:30
trip R3 B@08:13 C@08:40
trip R4 A@08:05 D@08:20 C@09:00
```

Hand case hand, expected output (first 20 lines):
```
Arrive C at 08:40
Take R1 from A at 08:00 to B at 08:10
Change at B
Take R3 from B at 08:13 to C at 08:40
```
