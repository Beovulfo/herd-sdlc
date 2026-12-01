# Evidence: bus-planner

Goal: Journey planner for city buses: earliest arrival, min transfer time, clear no-journey result, fast on large networks
Run at 2026-11-30T23:55:59Z on commit 2dcdb60e5615
Result: 6 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 6 of 6 checks failed before the work
Elapsed: 7m 26s from herd init to this verify; first verify at 1m 16s (wall clock, includes any waiting on the human)
Test budget: Tested: CLI `python3 planner.py NETWORK --from S --to D --depart HH:MM [--min-change N]` (tests in tests/, stdlib unittest). Hand-solved networks; random networks of 8 shapes (line, star, grid, loops, disconnected, dense, overnight, duplicated trips) compared to an independent brute-force that enumerates journeys; every printed journey re-checked for continuity and change time; a generated network of 5000 stops, 500 routes, ~400k stop times run under a time limit; every refusal. Not tested: real city feeds, walking between stops, calendars/service days, time zones, networks over 1M stop times, memory limits.
Known limits: Run time depends on the machine; the 20 second budget is for a normal laptop.
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> one text file: `stop ID [name]` lines, `route RID STOP1 STOP2 ...` lines, `trip RID T1 T2 ...` lines (one time per stop of the route); blank lines and `#` comments ignored (readings: the stops, the routes and their timetables; the same file with Windows line endings, extra spaces, comments and times written 8:05 or 08:05:00; a route listed with trips running past midnight (25:10), or a route that visits a stop twice); a start stop, a destination and a departure time -> arguments --from STOP_ID --to STOP_ID --depart TIME, TIME as HH:MM (readings: a start stop, a destination and a departure time; the departure time as 8:05 or 08:05:00, or after midnight such as 25:00; start and destination being the same stop)
Adversarial pass: 6 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_errors`); collision passing (check `python3 -m unittest tests.test_collision`, refuses `python3 planner.py tests/fixtures/dup_stop.txt --from A --to B --depart 08:00`); one-bad-part passing (check `python3 -m unittest tests.test_badpart`, refuses `python3 planner.py tests/fixtures/bad_unrelated_route.txt --from A --to B --depart 08:00`); recount passing (covered by C1); refusal passing (covered by C3); other-reading passing (check `python3 -m unittest tests.test_readings`, example `python3 planner.py {in} --from A --to D --depart 08:00`)
Risk: medium

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (0.3 s) | human | `python3 -m unittest tests.test_earliest` |
| C2 | passing (0.1 s) | human | `python3 -m unittest tests.test_transfer` |
| C3 | passing (0.3 s) | human | `python3 -m unittest tests.test_nojourney` |
| C4 | passing (3.7 s) | human | `python3 -m unittest tests.test_shapes tests.test_scale` |
| C5 | passing (3.4 s) | human | `python3 -m unittest tests.test_scale` |
| C6 | passing (1.1 s) | agent-proposed | `python3 -m unittest tests.test_errors` |

Coverage of human criteria (what each check proves and does not):
- C1: Proves earliest arrival equals an independent brute force on hand-solved and 300+ random small networks, and the printed rides and change stops form a valid journey. Does not prove which of several tied journeys is chosen.
- C2: Proves 3 minutes by default (2 minutes refused, exactly 3 accepted), --min-change N overrides it, staying on the same trip and boarding at the start need no change time. Does not prove walking changes, which are out of scope.
- C3: Proves exit 3, empty stdout and a stderr line starting `no journey` naming both stops and the time, on disconnected, too-late, change-too-short and wrong-direction cases, each confirmed by a plain reachability search. Unknown stops are a separate refusal.
- C4: Proves correct answers on seeded random generated networks of several shapes and sizes, compared to a brute force, and a 5000 stop, 500 route, ~400k stop time network answered within 20 seconds for 3 queries including load. Does not prove real city data or more than 1M stop times.
- C5: Proves the large network query runs within the 20 second budget and that growing the network 4 times does not grow the query time more than about 8 times, which rules out all-pairs or per-trip rescans. Not CPU-independent.

Caveats during the run: 1 found, 1 fixed, 0 open
- 52s decision: Format: one text file with 'stop ID [name]', 'route RID STOP...', 'trip RID T...' lines; CLI 'planner.py NETWORK --from S --to D --depart HH:MM [--min-change N]'. Output: 'arrive HH:MM' then one 'ride RID FROM HH:MM -> TO HH:MM' line per bus (consecutive rides are changes at the TO stop). No journey: exit 3, stdout empty, stderr 'no journey: ...'. Refusals (bad file, unknown stop, bad time): exit 2, one stderr line.
- 52s decision: Model: one service day, times HH:MM (hours up to 47, past midnight allowed), one time per stop, changes only at same stop id, no walking, min change 3 min default applies between different trips, not on same trip and not at boarding at start. Start==destination: 'arrive <depart>' with no rides. Any malformed record refuses the whole network (no skipping).
- 1m 06s decision: Ties between equally early journeys are broken arbitrarily; tests compare arrival time and validity only.
- 1m 14s tried: missing file, unreadable, empty file, malformed line, unknown directive, unknown stop in route/--from/--to, bad time, missing args, bad --min-change: exit 2, one stderr line, no Traceback
- 1m 15s tried: same stop id or route id defined twice with different data refused; two trips with identical times on one route both kept; two routes sharing stops both usable
- 1m 15s tried: a broken route/trip far from the query still refuses the whole file with its line number; nothing skipped
- 1m 15s tried: C1 re-derives arrival, ride continuity and change gaps from the printed output with separate brute-force code, on random networks
- 1m 15s tried: C3 confirms each no-journey with a plain reachability search on generated networks, and that no reachable query is refused; refusals listed: no journey, unknown stop, bad input
- 1m 15s tried: network read as plain file, as CRLF/spaces/comments with times 8:05 and 08:05:00, and past-midnight 25:10; departure given as 8:05, 08:05:00, 25:00; start==destination; generated without project code; same answers required
- 7m 42s found: tests/test_earliest.py named the owned case folder; herd rule forbids it
- 7m 43s fixed: replaced the owned-folder test with an inline copy of the hand case (same network, same expected output)
- 7m 43s decision: Algorithm: connection scan over all hops sorted by departure, one pass per query with early stop; a change needs arrival plus min-change; staying on a trip needs none; linear in timetable size
- 7m 43s decision: Tests call planner.main in process for random cases and subprocess for CLI, scale and error checks; speed and real exit codes
Note: 4 notes were logged within 5 s of each other, so their times show when they were written, not when found.

Example: `python3 planner.py {in} --from A --to D --depart 08:00`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- change_time: in 55cfc26214f0, out f73c7607f61e

Hand case change_time, input (first 20 lines):
```
# hand-solved: R2 at 08:11 is only 1 minute after R1 reaches B, so it is missed
stop A
stop B
stop C
stop D
route R1 A B C
trip R1 08:00 08:10 08:20
route R2 B D
trip R2 08:11 08:30
trip R2 08:13 08:40
route R3 A D
trip R3 08:00 09:30
```

Hand case change_time, expected output (first 20 lines):
```
arrive 08:40
ride R1 A 08:00 -> B 08:10
ride R2 B 08:13 -> D 08:40
```
