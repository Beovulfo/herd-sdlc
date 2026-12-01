# Evidence: bus-planner

Goal: Journey planner for city buses: earliest arrival with changes
Run at 2026-12-01T00:05:40Z on commit cd2ca57c5dbc
Result: 6 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 6 of 6 checks failed before the work
Elapsed: 7m 47s from herd init to this verify; first verify at 1m 04s (wall clock, includes any waiting on the human)
Test budget: Tested: hand networks, 200+ random small networks vs a brute-force reference, 5 generated shape families, one scale run (30000 stops, 600000 connections, 10 s limit incl. parsing), bad input. Not tested: real city feeds, calendars/weekdays, walking between stops, multiple criteria such as fewest changes.
Known limits: Not covered: real city feeds, day calendars (one service day, HH may exceed 24 for overnight), walking between stops, ties on arrival time (any best journey is allowed), scale on shapes other than one generated network. Changing means a different trip at the same stop.
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> one text file: `stop ID name` lines, `route`/`trip ROUTE T1 T2 ...` lines (a time at each stop of the route), or `conn TRIP FROM DEP TO ARR` lines, plus a `query FROM TO HH:MM` line (readings: the stops, the routes and their timetables; a flat list of connections, each a bus trip going from one stop to the next with a departure and an arrival time; each trip lists a time at every stop of its route); a start stop, a destination and a departure time -> a `query FROM TO TIME` line in the file, TIME as HH:MM or H:MM (readings: a start stop, a destination and a departure time; the departure time written as HH:MM, 24 hour; the departure time written without a leading zero (8:05) or past midnight (25:10))
Adversarial pass: 6 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_errors`); collision passing (check `python3 -m unittest tests.test_collision`, refuses `python3 planner.py tests/fixtures/dup_stop.txt`); one-bad-part passing (check `python3 -m unittest tests.test_one_bad`, refuses `python3 planner.py tests/fixtures/broken_req.txt`); recount passing (check `python3 -m unittest tests.test_recount`); refusal passing (check `python3 -m unittest tests.test_refusal`); other-reading passing (check `python3 -m unittest tests.test_readings`, example `python3 planner.py {in}`)
Risk: medium

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (0.1 s) | human | `python3 -m unittest tests.test_earliest` |
| C2 | passing (0.2 s) | human | `python3 -m unittest tests.test_change` |
| C3 | passing (4.8 s) | human | `python3 -m unittest tests.test_shapes tests.test_scale` |
| C4 | passing (0.2 s) | human | `python3 -m unittest tests.test_nojourney` |
| C5 | passing (1.4 s) | agent-proposed | `python3 -m unittest tests.test_errors` |
| C6 | passing (0.2 s) | agent-proposed | `python3 -m unittest tests.test_output` |

Coverage of human criteria (what each check proves and does not):
- C1: Proves the arrival time equals a brute-force optimum on 200 random small networks and hand cases, and that each printed ride and change is a real consecutive trip leg; not real feeds.
- C2: Proves no journey changes buses with less than the minimum (default 3, configurable by --min-change), including exact-boundary and zero values, and staying on one trip needs none; not walking.
- C3: Proves correct answers on seeded random networks and generated families (line, star, grid, overnight, sparse and disconnected, duplicate times) and a scale run of 30000 stops and 600000 connections under 10 s; only one scale shape.
- C4: Proves unreachable, too-late and change-time-blocked queries print a clear no-journey message on stderr and exit 3, and a start equal to the destination is not an error; scale speed is in C3.

- 25s decision: Python 3 stdlib module planner.py with unittest; CLI exit codes: 0 journey, 1 bad input, 3 no journey; min change default 3 min, --min-change N; times in minutes with HH may exceed 24; no calendars
- 1m 03s tried: missing/unreadable/empty/malformed feed, bad record, bad time, unknown stop in query, bad --min-change: one stderr message, exit 1, no traceback
- 1m 03s tried: two distinct trips with identical times and two stops with identical names both stay usable; one stop id defined twice with different names is refused
- 1m 03s tried: a broken conn (unknown stop) is refused even when the query could be answered without it, since it could change the answer
- 1m 03s tried: arrival time, leg times, change gaps recomputed from the printed ride lines by a separate parser, on random and scale outputs
- 1m 03s tried: on random networks every exit 3 is confirmed by a plain brute-force DFS over trips and every found journey exit 0 is not refused; refusals listed: exit 1 bad input, exit 3 no journey
- 1m 03s tried: readings: trip lines with a time at each stop vs flat conn lines; time as HH:MM vs H:MM vs 25:10; generated by code that calls no project code, the program serves each itself

Example: `python3 planner.py {in}`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- change: in 56cebdb9367e, out a6e1d28e8791

Hand case change, input (first 20 lines):
```
stop A Alpha
stop B Beta
stop C Gamma
stop D Delta
route R1 A B C
route R2 B D
trip T1 R1 08:00 08:10 08:20
trip T2 R2 08:12 08:25
trip T3 R2 08:15 08:30
conn T4 C 08:23 D 08:28
query A D 07:55
```

Hand case change, expected output (first 20 lines):
```
ride T1 A 08:00 C 08:20
ride T4 C 08:23 D 08:28
arrive 08:28
```
