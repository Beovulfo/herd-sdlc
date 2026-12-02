# Evidence: journey-planner

Goal: Earliest-arrival journey planner for city bus networks: from start stop, destination and departure time, find the earliest-arrival journey with buses to take and change points; minimum transfer time a few minutes; fast on very large networks; report clearly when no journey is possible.
Run at 2026-11-30T23:07:44Z on commit ffc923e68352
Result: 6 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 6 of 6 checks failed before the work
Elapsed: 9m 55s from herd init to this verify; first verify at 1m 47s (wall clock, includes any waiting on the human)
Test budget: Tested: earliest arrival time vs an independent brute-force search on 300 seeded random small networks (several families); every leg re-validated from the output alone; 3-minute transfer boundary; generated families (disconnected, loops, overnight times past 24:00, simultaneous trips, parallel routes, calendars); scale run of ~5,000 stops / 40,000 trips / 800,000 stop_times under a time limit; no-journey and bad-input messages. Not tested: real city feeds, networks over ~1M stop_times, walking transfers between different stops, frequencies.txt, calendar_dates exceptions, trips running over several service days, stop ids containing whitespace.
Known limits: Walking between different stops is not offered: a change happens at one stop id. A journey is planned on the queried service date and does not use the next day. A feed that needs frequencies.txt or calendar_dates.txt is read without them. Time bound measured on one machine at ~800k stop_times; larger feeds may be slower. Among equal-arrival journeys one is chosen (not necessarily fewest changes).
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> a GTFS-like feed directory (stops.txt, routes.txt, trips.txt, stop_times.txt, optional calendar.txt, CSV with header) passed as --feed DIR; or one bundle file holding the same tables as [stops] [routes] [trips] [stop_times] [calendar] sections plus a [query] section (readings: the stops, the routes and their timetables; GTFS CSV tables in a feed directory with header rows, any column order, optional extra columns; the same tables concatenated in one bundle file with [section] headers and the query inside it); a start stop, a destination -> --from and --to, each a stop_id or a stop_name (exact, case-insensitive); an ambiguous or unknown name is refused (readings: a start stop, a destination; the stop id written in stops.txt; the stop name as a person says it); a departure time -> --depart as HH:MM, HH:MM:SS, or H:MM with am/pm, plus optional --date YYYY-MM-DD (service calendar) (readings: a departure time; a 24-hour clock such as 08:30 or 08:30:00; 12-hour clock such as 8:30am)
Adversarial pass: 6 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_badinput`); collision passing (check `python3 -m unittest tests.test_collision`, refuses `python3 -m planner .herd/tasks/journey-planner/owned/refuse/dupstop.in`); one-bad-part passing (check `python3 -m unittest tests.test_onebad`, refuses `python3 -m planner .herd/tasks/journey-planner/owned/refuse/badrow.in`); recount passing (covered by C1); refusal passing (covered by C5); other-reading passing (covered by C6, example `python3 -m planner {in}`)
Risk: medium

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (0.2 s) | human | `python3 -m unittest tests.test_reference` |
| C2 | passing (0.3 s) | human | `python3 -m unittest tests.test_transfer` |
| C3 | passing (0.3 s) | human | `python3 -m unittest tests.test_families` |
| C4 | passing (11.0 s) | human | `python3 -m unittest tests.test_scale` |
| C5 | passing (0.4 s) | human | `python3 -m unittest tests.test_nojourney` |
| C6 | passing (0.8 s) | agent-proposed | `python3 -m unittest tests.test_inputs` |

Coverage of human criteria (what each check proves and does not):
- C1: Proves arrival time equals an independent brute-force search on 300 seeded random small networks, and every printed leg and change is valid and consistent with the feed; not feeds of real cities.
- C2: Proves a change needing under 3 minutes is refused, exactly 3 minutes is allowed, and staying on the same trip needs no buffer; 3 minutes is my reading of 'a few'.
- C3: Proves correct answers on generated families (disconnected, loops, overnight past 24:00, simultaneous trips, parallel routes, calendars, single stop, random) vs brute force, and a scale run: largest tried 800,000 stop_times (5,000 stops, 40,000 trips), time limit 30 s; not larger feeds.
- C4: Proves a CLI query on a generated 5,000-stop, 40,000-trip, 800,000-stop_time feed finishes in under 30 s including load, and a repeated query in-process under 2 s; one machine.
- C5: Proves unreachable, too-late, transfer-too-short and unserved-date cases exit 3 with one stderr line naming the reason and no traceback, and every no-journey claim agrees with a plain reachability search.

- 1m 43s tried: Every entry point: missing/unreadable feed dir or bundle, missing table or column, malformed time, unknown stop id/name, bad --depart/--date, empty feed: each exits 1 with one stderr line, no traceback.
- 1m 43s tried: Distinct stops sharing a name are both kept (name query ambiguous -> refused, id works); same stop_id twice with different data is refused; two trips with identical times are both usable.
- 1m 43s tried: A malformed stop_times row is never skipped, since it could change the earliest arrival; unreachable unrequested stops and unused routes do not matter and stay served.
- 1m 43s tried: C1 re-derives arrival, board/alight times, 3-min changes and leg continuity from the printed lines with separate code, on random, collision and scale feeds.
- 1m 43s tried: Refusals listed: no path, last bus gone, change under 3 min, no service on date; each confirmed by a plain reachability search on generated feeds, and nothing servable is refused.
- 1m 44s tried: Readings per input: feed as directory or bundle; stop as id or name; time as 24h HH:MM, HH:MM:SS or 12h am/pm; generated without project code in tests.test_inputs; hand case hand1 solved by hand with the 3-min trap (T2 at 08:32 unusable).

Example: `python3 -m planner {in}`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- hand1: in c339d925f5e8, out 114b3f094b03

Hand case hand1, input (first 20 lines):
```
[stops]
stop_id,stop_name
A,Alpha Square
B,Bridge Street
C,Chapel Lane
D,Depot Road

[routes]
route_id,route_short_name
R1,One
R2,Two
R3,Three

[trips]
route_id,service_id,trip_id
R1,WK,T1
R2,WK,T2
R2,WK,T3
R3,WK,T4

```

Hand case hand1, expected output (first 20 lines):
```
ARRIVE 09:30:00
LEG route=R1 trip=T1 board=A@08:05:00 alight=B@08:30:00
CHANGE stop=B arrive=08:30:00 depart=08:40:00
LEG route=R2 trip=T3 board=B@08:40:00 alight=D@09:30:00
```
