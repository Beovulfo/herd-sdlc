# Evidence: journey-planner

Goal: Build a journey planner for city buses: reads stops, routes and timetables; for a start stop, destination and departure time returns the earliest-arrival journey with buses and change stops; min change time; fast on large networks; clear no-journey result
Run at 2026-11-30T23:46:39Z on commit 7471322656a3
Result: 5 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 5 of 5 checks failed before the work
Elapsed: 13m 46s from herd init to this verify; first verify at 5m 15s (wall clock, includes any waiting on the human)
Test budget: Tested through the command line (planner.py FEED --from --to --depart) at the process level. Earliest arrival checked against a brute-force search on 150 tiny networks and against an independent connection scan on about 500 generated networks of several shapes (overnight, loops, waiting buses, zero hops, dense, sparse, 600-leg chain), plus one scale network of 5,000 stops and 300,000 stop times with a 10 s budget per query. Not tested: real city feeds, networks above 300,000 stop times, several queries per run, memory use, other machines' speed.
Known limits: The feed covers one service day (no repeat on the next day, no calendars); a change happens at the same stop (no walking between stops); stop and route ids are unique. The 10 s budget holds on a normal laptop; a slow or loaded machine may exceed it. Feed format (JSON) is my choice: the request names none.
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> one JSON file: stops (id, optional name); routes (id, ordered stops, trips with one time per stop); times as H:MM, HH:MM or HH:MM:SS, hours may pass 24 (readings: the stops, the routes and their timetables; one feed file listing stops, routes and a time per stop per trip (HH:MM); the same feed with seconds, hours past 24 for overnight, or midnight wrap written as 00:10 after 23:50; the same feed where a bus waits at a stop, so a stop has an arrival and a later departure time); a start stop, a destination -> --from and --to: a stop id, or a unique stop name (readings: a start stop, a destination; both given by stop id; both given by the stop's name); a departure time -> --depart: H:MM, HH:MM or HH:MM:SS, may be 24:00 or later (readings: a departure time; such as 08:30; a departure time such as 8:30 or 08:30:00, or one past midnight such as 25:10)
Adversarial pass: 6 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_planner.TestBadInput.test_feed_file tests.test_planner.TestBadInput.test_feed_content tests.test_planner.TestBadInput.test_arguments tests.test_planner.TestMinChange.test_bad_min_change_refused`); collision passing (check `python3 -m unittest tests.test_planner.TestBadInput.test_collision_contradiction_refused_identical_repeat_accepted tests.test_planner.TestRecount.test_colliding_names_and_duplicate_trips`, refuses `python3 planner.py tests/data/contradict.json --from B --to A --depart 08:00`); one-bad-part passing (check `python3 -m unittest tests.test_planner.TestBadInput.test_one_broken_entry_refuses_the_run`, refuses `python3 planner.py tests/data/broken_part.json --from A --to B --depart 08:00`); recount passing (check `python3 -m unittest tests.test_planner.TestRecount`); refusal passing (check `python3 -m unittest tests.test_planner.TestRefusal tests.test_planner.TestNoJourney`); other-reading passing (check `python3 -m unittest tests.test_planner.TestOtherReading`, example `python3 planner.py {in} --from A --to D --depart 08:00`)
Risk: medium

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (8.7 s) | human | `python3 -m unittest tests.test_planner.TestEarliest` |
| C2 | passing (7.5 s) | human | `python3 -m unittest tests.test_planner.TestMinChange` |
| C3 | passing (20.0 s) | human | `python3 -m unittest tests.test_planner.TestShapes` |
| C4 | passing (4.3 s) | human | `python3 -m unittest tests.test_planner.TestScale tests.test_planner.TestNoJourney` |
| C5 | passing (0.2 s) | agent-proposed | `python3 -m unittest tests.test_planner.TestOutput` |

Coverage of human criteria (what each check proves and does not):
- C1: Arrival time compared with a brute-force search on 150 tiny networks and a connection scan on random ones; each reported leg re-checked against the feed. Not real city data.
- C2: Hand cases at gaps of 2, 3 and 4 minutes, default 3 and settable values, staying on one bus needs no change time, 120 random networks with random change times. No walking between stops.
- C3: Seeded random networks of several shapes: overnight and midnight wrap, loop routes, waiting buses, zero-minute hops, dense and sparse, empty routes, a 600-leg chain, 60 stops. Scale is in C4. Not every real-world feed quirk.
- C4: Four queries on a 5,000-stop, 300,000-stop-time network, each under 10 s with feed load, answers equal to the reference; no-journey cases (disconnected, one-way, too late, short change) print a clear message, exit 0.

Caveats during the run: 1 found, 1 fixed, 0 open
- 4m 49s decision: Feed is one JSON file (request names no format); one service day, no calendars; no walking; min change default 3 min via --min-change; no-journey is exit 0, errors exit 1; see SPEC.md and ANSWERS.md
- 4m 50s decision: Whole feed is validated: any broken entry refuses the run, because skipping could change an answer
- 4m 50s decision: Risk medium: criteria need no human confirmation
- 5m 10s tried: Every entry point: feed file (missing, empty, not JSON, wrong type, missing keys), feed content (unknown stop, wrong time count, bad time text, wrong types, missing ids), arguments (unknown/empty stop, bad time, missing options, bad --min-change): one stderr message, exit 1, no traceback, nothing on stdout
- 5m 10s tried: Two cases: stops sharing a name and identical duplicate trips are all served (ambiguous name refused, id works); one stop id given twice with different names, or a route id twice with different data, is refused; identical repeats accepted
- 5m 10s tried: A broken route (trip with a missing time) that the asked journey would not use still refuses the run with a message, because skipping could change an answer; an unknown requested stop also fails
- 5m 10s tried: Every printed number recomputed from the output with separate code: leg times against the feed, each change wait equals next departure minus arrival, arrival equals last leg and the reference, change count equals legs minus one; on 60 generated networks and a name-collision network with duplicate trips
- 5m 10s tried: Each 'No journey possible' on 120 generated networks confirmed by a separate brute-force search (both outcomes present, at least 10 each); every stop of a feed is servable, never refused; hand cases for disconnected, wrong direction, too late, change too short
- 5m 11s tried: Readings: stops/routes/timetables as HH:MM, H:MM, HH:MM:SS, past-24h hours, midnight wrap, or arrive/depart pairs; stops by id or by name; departure as 08:00, 8:00, 08:00:00 or past midnight; generated by test code that calls no project code, all must give the reference arrival. Hand case: owned/cases/hand
- 10m 12s found: TestRecount header regex used groups 6 and 7 of a pattern with 6 groups: IndexError in the test (test bug, not a program bug)
- 12m 19s fixed: Test group index fixed to 5 and 6 (arriving time); assertion unchanged
Note: 3 notes were logged within 5 s of each other, so their times show when they were written, not when found.

Example: `python3 planner.py {in} --from A --to D --depart 08:00`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- hand: in 65e6c2eb24a3, out b5405824ed18

Hand case hand, input (first 20 lines):
```
{"stops": [{"id": "A"}, {"id": "B"}, {"id": "C"}, {"id": "D"}],
 "routes": [
  {"id": "R1", "stops": ["A", "B", "C"], "trips": [["08:05", "08:15", "08:25"]]},
  {"id": "R2", "stops": ["C", "D"], "trips": [["08:27", "08:40"], ["08:30", "08:50"]]},
  {"id": "R3", "stops": ["A", "D"], "trips": [["09:00", "09:20"]]}
 ]}
```

Hand case hand, expected output (first 20 lines):
```
Journey from A to D, leaving 08:00, arriving 08:50
Take R1: A 08:05 -> C 08:25
Change at C (5 min)
Take R2: C 08:30 -> D 08:50
```
