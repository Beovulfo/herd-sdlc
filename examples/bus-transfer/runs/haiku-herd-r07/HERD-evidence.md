# Evidence: journey-planner

Goal: Journey planner for city buses: earliest-arrival journey with transfers, fast on big networks, clear when impossible
Run at 2026-11-30T23:31:28Z on commit 94b9aafd597b
Result: 6 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 6 of 6 checks failed before the work
Elapsed: 9m 57s from herd init to this verify; first verify at 1m 23s (wall clock, includes any waiting on the human)
Test budget: Tested: exact earliest arrival against a plain brute-force oracle (separate code) on a known network and on generated families (line, star, grid, loops, dense random, disconnected, duplicated times); transfer rule; refusals; one scale run of 10000 stops / 800 routes / 600k stop-times under 10 s wall clock; several trips per route and after-midnight times. Not tested: real city data, multiple service days or calendars, walking between stops, fares, memory limits, networks above 600k stop-times.
Known limits: Timetables describe one service day with no calendar or dates; hours may exceed 24 without bound. The change time applies between different buses at the same stop; walking between different stops is not modelled. The scale claim holds for the one generated size and this machine, not for every very big network.
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> one JSON file: stops (id list), routes (id, stop sequence, and either explicit trips as a time per stop or a frequency: first, last, every_min, run offsets) (readings: the stops, the routes and their timetables; the network as one JSON file with each trip as a list of times, one per stop of the route; each route timetable given as a frequency (first bus, last bus, every N minutes, minutes from the first stop) instead of listed trips; the same network with stops identified by id and a display name that may repeat between two different stops); a start stop, a destination and a departure time -> query object in the same JSON file: from (stop id), to (stop id), depart (time string) (readings: a start stop, a destination and a departure time; the departure time as HH:MM, 24-hour, such as 08:05; the departure time written H:MM or HH:MM:SS (8:05, 08:05:00); a departure time after midnight written with hours of 24 or more (25:10))
Adversarial pass: 6 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_badinput`); collision passing (check `python3 -m unittest tests.test_collision`, refuses `python3 planner.py tests/fixtures/dup_route.json`); one-bad-part passing (check `python3 -m unittest tests.test_onebad`, refuses `python3 planner.py tests/fixtures/short_trip.json`); recount passing (check `python3 -m unittest tests.test_recount`); refusal passing (check `python3 -m unittest tests.test_refusal`); other-reading passing (check `python3 -m unittest tests.test_otherreading`, example `python3 planner.py {in}`)
Risk: medium

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (13.7 s) | human | `python3 -m unittest tests.test_earliest` |
| C2 | passing (0.5 s) | human | `python3 -m unittest tests.test_transfer` |
| C3 | passing (4.4 s) | human | `python3 -m unittest tests.test_impossible` |
| C4 | passing (1.6 s) | human | `python3 -m unittest tests.test_scale` |
| C5 | passing (7.6 s) | human | `python3 -m unittest tests.test_any_network tests.test_services` |
| C6 | passing (0.2 s) | agent-proposed | `python3 -m unittest tests.test_output_format` |

Coverage of human criteria (what each check proves and does not):
- C1: Proves the exact earliest arrival time and a valid, consistent leg list on a hand-checked network and on random networks of 6 shapes, against a brute-force oracle that shares no code with the planner; not real city data.
- C2: Proves a change under 3 minutes is never used, exactly 3 minutes is allowed, staying on the same bus needs none, and boarding the first bus needs none; not other minimum values beyond one configured value.
- C3: Proves disconnected, too-late, missed-by-transfer-rule and unknown-stop cases give one clear stderr message and exit 1 with no traceback, and agree with a plain search on random networks; not every kind of malformed file.
- C4: Proves one query on a generated network of 10000 stops, 800 routes and about 600000 stop-times, file load included, finishes within 10 s and answers correctly against the oracle on a sampled query; not larger networks.
- C5: Proves exact earliest arrival vs the oracle on generated networks of line, star, grid, loop, dense, disconnected and random shapes, with several trips per route, frequency timetables, overtaking trips and times past 24:00; big size is only C4.

- 1m 21s tried: every entry point: missing file, unreadable, bad JSON, wrong types, empty stops, unknown stop in route or query, bad time strings, wrong trip length, backwards times, missing query keys: one 'error:' line, exit 2, no traceback
- 1m 21s tried: two routes with same id and different data refused; two distinct stops sharing a display name, and two routes with identical stop sequences and identical times, both still counted
- 1m 21s tried: a route on the requested path with a trip of the wrong length is refused; any malformed route is refused (not skipped) since irrelevance cannot be known before reading
- 1m 21s tried: recompute arrival time, each leg's board/alight times against the timetable and change gaps >= min_transfer from the printed output with a separate parser, on generated and duplicate-time networks
- 1m 21s tried: every 'no journey' on random networks confirmed by a plain brute-force reachability search; nothing reachable is refused; list: unknown stop, unreachable, too late, blocked by change time
- 1m 22s tried: network readings (explicit trips, frequency timetable, repeated display names) and departure readings (08:05, 8:05, 08:05:00, 25:10) generated by code that calls no planner code; each must give the same expected answer

Example: `python3 planner.py {in}`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- hand1: in c348ee28c0cd, out 3dff6ea7c9f1

Hand case hand1, input (first 20 lines):
```
{
  "min_transfer_min": 3,
  "stops": ["A", "B", "C"],
  "routes": [
    {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
    {"id": "R2", "stops": ["B", "C"], "trips": [["08:12", "08:20"], ["08:15", "08:25"]]},
    {"id": "R3", "stops": ["A", "C"], "trips": [["08:00", "08:40"]]}
  ],
  "query": {"from": "A", "to": "C", "depart": "08:00"}
}
```

Hand case hand1, expected output (first 20 lines):
```
depart 08:00 from A
board R1 at A 08:00
alight R1 at B 08:10
board R2 at B 08:15
alight R2 at C 08:25
arrive C 08:25
```
