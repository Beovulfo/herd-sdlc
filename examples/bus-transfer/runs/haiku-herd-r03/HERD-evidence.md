# Evidence: bus-journey-planner

Goal: Earliest-arrival bus journey planner (library + CLI) for any network size, with min transfer time and explicit no-journey result
Run at 2026-11-30T22:46:05Z on commit 2c6a789a0fa0
Result: 6 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 6 of 6 checks failed before the work
Elapsed: 8m 07s from herd init to this verify; first verify at 1m 21s (wall clock, includes any waiting on the human)
Test budget: Tested: earliest arrival vs an independent brute-force oracle on 300 random small networks (loops, shared stops, parallel routes, overnight times >24:00, same-stop repeats, equal times); transfer minimum 3 min incl. boundary 2:59/3:00; unreachable/unknown/same-stop results; 1 generated network of 2000 stops, 150 routes, ~60000 trips timed under 5 s per query. Not tested: real city feeds, walking transfers, multiple days or calendars, fares, fewest-transfers tie-break, a network beyond the generated one, other machines' speed.
Known limits: Timetables are one service day with times that may pass 24:00; a change happens at one stop id only, minimum 3 minutes by default and configurable. Size is proven only up to the generated network; the time limit depends on machine speed. Equal-arrival ties are broken arbitrarily but validly.
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> one JSON file: {stops:[{id,name}], routes:[{id, stops:[stop ids in order], trips:[{id, times:[entry per stop]}]}]}; entry is "HH:MM", "HH:MM:SS" or {"arrive":..,"depart":..}; HH may exceed 23 for after midnight (readings: the stops, the routes and their timetables; each timetable entry is one time 'HH:MM' (arrive = depart); each timetable entry has a separate arrival and departure time (bus waits at the stop), times as HH:MM:SS); a start stop, a destination and a departure time -> CLI: python3 -m busplanner NETWORK.json FROM TO TIME [--json] [--min-transfer MIN]; library: plan(network, origin, dest, depart_seconds, min_transfer=180) (readings: a start stop, a destination and a departure time; stops given by name instead of id (unique name accepted, ambiguous name refused); departure written 8:00, 08:00 or 08:00:00)
Adversarial pass: 7 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_badinput -v`); collision passing (check `python3 -m unittest tests.test_collision -v`, refuses `sh -c 'printf %s "{\"stops\":[{\"id\":\"A\",\"name\":\"X\"},{\"id\":\"A\",\"name\":\"Y\"}],\"routes\":[]}" > $TMPDIR/dup.json; python3 -m busplanner $TMPDIR/dup.json A A 08:00'`); one-bad-part passing (check `python3 -m unittest tests.test_onebad -v`, refuses `sh -c 'printf %s "{\"stops\":[{\"id\":\"A\",\"name\":\"a\"},{\"id\":\"B\",\"name\":\"b\"}],\"routes\":[{\"id\":\"R\",\"stops\":[\"A\",\"B\"],\"trips\":[{\"id\":\"T\",\"times\":[\"09:00\",\"08:00\"]}]}]}" > $TMPDIR/bad.json; python3 -m busplanner $TMPDIR/bad.json A B 07:00'`); recount passing (check `python3 -m unittest tests.test_recount -v`); refusal passing (check `python3 -m unittest tests.test_refusal -v`); other-reading passing (check `python3 -m unittest tests.test_readings -v`, example `python3 -m busplanner {in} A C 08:00`)
Risk: medium
C3 says 'any'; narrowed by: Timetables are one service day with times that may pass 24:00; a change happens at one stop id only, minimum 3 minutes by default and configurable.
C3 says 'any'; narrowed by: Size is proven only up to the generated network; the time limit depends on machine speed.

Warnings from herd check:
- C3 says 'any', but 2 known limits narrow it ("Timetables are one service day with times that may pass 24:00; a change happens at one stop id only, minimum 3 minutes by default and configurable."): test the claim under each limit, or lift it; each is shown to the human as not proven

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (0.3 s) | human | `python3 -m unittest tests.test_earliest -v` |
| C2 | passing (0.2 s) | human | `python3 -m unittest tests.test_transfer -v` |
| C3 | passing (3.4 s) | human | `python3 -m unittest tests.test_scale -v` |
| C4 | passing (5.9 s) | human | `python3 -m unittest tests.test_speed tests.test_nojourney -v` |
| C5 | passing (0.7 s) | agent-proposed | `python3 -m unittest tests.test_cli -v` |
| C6 | passing (0.2 s) | agent-proposed | `python3 -m unittest tests.test_validation -v` |

Coverage of human criteria (what each check proves and does not):
- C1: Proves arrival time equals an independent brute-force optimum on 300 random networks and that each leg lists trip, board and alight stop and time; misses real-world feeds and tie-break choices.
- C2: Proves a change with 2:59 slack is rejected and 3:00 accepted, the default is 3 min, the option changes it, and no returned journey has a change under the minimum; misses walking transfers.
- C3: Proves optimal answers on random networks of varied shape (chains, hubs, loops, overnight, dense and sparse) and a query on a 2000-stop, 150-route, ~60000-trip network; largest size tried is that one; misses larger feeds.
- C4: Proves 20 queries on the 60000-trip network each answer in under 5 s (limit, largest size tried) and a distinct no-journey result in library and CLI for unreachable, too-late, missed-by-transfer and unknown-stop cases; misses malformed files.

Caveats during the run: 1 found, 0 fixed, 0 open
- 34s decision: Planner is a Python package busplanner (library plan() + CLI python3 -m busplanner); input JSON stops/routes/trips with HH:MM times, one time per stop (arrival=departure); min transfer default 180 s, applies whenever the next leg is a different trip, not at origin; no walking; one service day, HH may exceed 23
- 34s decision: Algorithm: connection scan over time-sorted connections (or RAPTOR); timed check on generated 2000-stop/60000-trip network; correctness vs brute-force oracle
- 1m 19s tried: CLI and loader: missing file, directory, unreadable, empty file, invalid JSON, wrong types, bad time/stop arguments, unknown stop, empty network: one message, exit 1, no traceback
- 1m 19s tried: Two stops with the same name but distinct ids both counted (name query ambiguous -> refused); same id with different data, duplicate route or trip id: refused
- 1m 20s tried: A trip with decreasing times is never skipped silently, even when the query could be answered without it: whole file refused; valid trips on a route with one bad trip are not dropped
- 1m 20s tried: On random networks, recompute from the printed legs with separate code: each leg is a real timetable entry, consecutive legs connect at one stop with slack >= min transfer, printed arrival equals last leg alight time, first board >= departure
- 1m 20s tried: No-journey and unknown-stop claims confirmed by a plain brute-force DFS/Bellman-Ford over trips on random networks; nothing servable is refused (including connections needing exactly 3:00 slack, loops, overnight)
- 1m 20s tried: Readings generated with code not calling the project: times as HH:MM, HH:MM:SS and {arrive,depart}; stops by id or unique name; departure 8:00/08:00/08:00:00; all give the same journey. Hand case two-bus: change at B with 5 min slack, T2 rejected at 2 min
- 1m 20s tried: Quantifier attack: tests.test_scale and tests.test_earliest run 300 random networks of varied shape plus a 2000-stop/150-route/60000-trip network, disconnected and degenerate (single stop, no trips, one trip) cases, timed < 5 s per query
- 8m 20s decision: Connection scan with one earliest label per stop and trip marking; a later arrival never lets a rider catch a bus an earlier arrival misses; reason: work grows with hops after departure, no brute force; override: change planner.py
- 8m 20s decision: Any malformed entry refuses the whole network; reason: nothing is dropped silently (C6); override: skip bad trips with a warning
- 8m 20s found: herd check warning on C3: 'any' is narrowed by one service day and stop-id-only transfers; the 2000-stop chain query S0->S1350 is unreachable in one day, tested as refused with a reason
Note: 3 notes were logged within 5 s of each other, so their times show when they were written, not when found.

Example: `python3 -m busplanner {in} A C 08:00`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- two-bus: in 06319cb98ef7, out 915438aebe34

Hand case two-bus, input (first 20 lines):
```
{"stops":[{"id":"A","name":"Alpha"},{"id":"B","name":"Bravo"},{"id":"C","name":"Charlie"}],
 "routes":[
  {"id":"R1","stops":["A","B"],"trips":[{"id":"T1","times":["08:05","08:20"]}]},
  {"id":"R2","stops":["B","C"],"trips":[{"id":"T2","times":["08:22","08:40"]},{"id":"T3","times":["08:25","08:50"]}]},
  {"id":"R3","stops":["A","C"],"trips":[{"id":"T4","times":["08:00","09:30"]}]}
 ]}
```

Hand case two-bus, expected output (first 20 lines):
```
R1/T1 A 08:05 -> B 08:20
change at B
R2/T3 B 08:25 -> C 08:50
arrive C 08:50
```
