# Evidence: bus-journey-planner

Goal: Earliest-arrival journey planner for city buses: stops, routes, timetables; start, destination, departure time -> buses and changes; min transfer time; fast on big networks; clear when impossible
Run at 2026-11-30T22:55:59Z on commit 1b61b936f52d
Result: 6 passing, 0 failing, 0 unchecked
Design: claude-sonnet-5-5, herd-designer (sonnet asked)
First verify: 6 of 6 checks failed before the work
Elapsed: 8m 35s from herd init to this verify; first verify at 1m 21s (wall clock, includes any waiting on the human)
Test budget: Tested: Python library busplanner (Connection Scan) and CLI `python3 -m busplanner NETWORK FROM TO TIME [--min-transfer MIN]`, against a naive fixpoint oracle on seeded random networks of 5 shapes (line, star, grid, random, loop/past-midnight), transfer boundaries, impossible journeys, a 5000-stop/30000-trip scale run with time limits (CLI run <= 10 s, query after load <= 2 s), and a path-explosion ladder network. Not tested: real city data, several service days, walking between stops, memory limits, concurrent use.
Known limits: One service day (times may pass 24:00, e.g. 25:10); no walking between different stops, so changes happen at one stop only; a stop time is one time (no separate arrival and departure); minimum transfer is the same at every stop; the speed budget is measured on a generated network of about 600000 stop times.
Inputs (as you described them -> as the program receives them): the stops, the routes and their timetables -> one text file, lines `stop <id> [<name>]`, `route <id>`, then `trip <trip-id> <stop> <time> <stop> <time> ...` lines belonging to the latest route line; '#' lines and blank lines ignored (readings: the stops, the routes and their timetables; one file in the line format above with times HH:MM; the same with times HH:MM:SS (seconds given); the same with trips that run past midnight (times such as 25:10) and with stops listed without a name); a start stop, a destination -> two command line arguments or two function arguments, each a stop id or a stop name (readings: a start stop, a destination; a start stop and a destination given as stop ids; a start stop and a destination given as stop names); a departure time -> one command line argument or function argument, a time of day (readings: a departure time; a departure time as HH:MM; a departure time as HH:MM:SS; a departure time as H:MM without a leading zero)
Adversarial pass: 6 attempts recorded; bad-input passing (check `python3 -m unittest tests.test_errors`); collision passing (check `python3 -m unittest tests.test_collision`, refuses `f=$(mktemp); printf 'stop A\nstop B\nroute R\ntrip T1 A 08:00 B 08:10\ntrip T1 A 09:00 B 09:10\n' > $f; python3 -m busplanner $f A B 08:00`); one-bad-part passing (check `python3 -m unittest tests.test_bad_part`, refuses `f=$(mktemp); printf 'stop A\nstop B\nroute R\ntrip T1 A 08:00 B 08:10\ntrip T2 A 09:00 Z 09:10\n' > $f; python3 -m busplanner $f A B 08:00`); recount passing (check `python3 -m unittest tests.test_recount`); refusal passing (check `python3 -m unittest tests.test_refusal`); other-reading passing (check `python3 -m unittest tests.test_readings`, example `python3 -m busplanner {in} A D 08:00`)
Risk: medium
C3 says 'any'; narrowed by: One service day (times may pass 24:00, e.g. 25:10); no walking between different stops, so changes happen at one stop only; a stop time is one time (no separate arrival and departure); minimum transfer is the same at every stop; the speed budget is measured on a generated network of about 600000 stop times.

Warnings from herd check:
- C3 says 'any', but 1 known limit narrows it ("One service day (times may pass 24:00, e.g. 25:10); no walking between different stops, so changes happen at one stop only; a stop time is one time (no separate arrival and departure); minimum transfer is the same at every stop; the speed budget is measured on a generated network of about 600000 stop times."): test the claim under each limit, or lift it; each is shown to the human as not proven

| id | status | source | check |
| --- | --- | --- | --- |
| C1 | passing (0.2 s) | human | `python3 -m unittest tests.test_earliest` |
| C2 | passing (0.1 s) | human | `python3 -m unittest tests.test_transfer` |
| C3 | passing (0.2 s) | human | `python3 -m unittest tests.test_any_network` |
| C4 | passing (3.1 s) | human | `python3 -m unittest tests.test_speed` |
| C5 | passing (0.3 s) | human | `python3 -m unittest tests.test_impossible` |
| C6 | passing (0.4 s) | agent-proposed | `python3 -m unittest tests.test_cli` |

Coverage of human criteria (what each check proves and does not):
- C1: Compares arrival time with a naive oracle on seeded random networks of 5 shapes, and recounts rides and changes from the output; misses real city data and walking changes.
- C2: Proves a change needs min-transfer (default 3 min, configurable) at the exact boundary 2:59 fail / 3:00 pass, same-trip no penalty, and on generated networks every change in the output obeys it; misses per-stop transfer times.
- C3: Generated networks of line, star, grid, random and loop shapes, plus degenerate (one stop, no trips, one trip, past-midnight, simultaneous departures) and a path-explosion ladder and a 5000-stop scale network; misses real feeds.
- C4: Budget: network of 5000 stops, 30000 trips (about 600000 stop times) loads and answers in <= 10 s through the CLI, and a query after load takes <= 2 s; misses other machines and larger sizes.
- C5: Disconnected stops, departing after the last bus, a change too tight by one second: each prints `no journey possible from X to Y departing T` on stderr, exits 1, no traceback; confirmed by a plain search on generated networks.

Caveats during the run: 1 found, 1 fixed, 0 open
- 1m 07s decision: Language: Python 3 stdlib only, package busplanner (library plan() plus CLI python3 -m busplanner NETWORK FROM TO TIME [--min-transfer MIN]); herd.py is Python so no extra toolchain, tests use unittest
- 1m 07s decision: Algorithm: Connection Scan (connections sorted by departure, one pass) with trip-boarded tracking; no path enumeration. Min transfer default 3 min, configurable; applies only when changing to a different trip at a stop; boarding at the start has no penalty
- 1m 07s decision: Input format: one text file, lines 'stop <id> [<name>]', 'route <id>', 'trip <trip-id> <stop> <time> ...'; times HH:MM or HH:MM:SS, may pass 24:00; start/destination accept stop id or unique stop name (id wins; ambiguous name refused); departure time HH:MM, HH:MM:SS or H:MM
- 1m 07s decision: Output: stdout 'arrive <time>', then 'ride <route> <trip> <from> <dep> -> <to> <arr>' per ride and 'change at <stop>' between rides; start==destination prints 'arrive <departure time>' with no rides. No journey: stderr 'no journey possible from X to Y departing T', exit 1. Bad input: one stderr line, exit 2, no traceback
- 1m 07s decision: Refusals: malformed lines, unknown stop in a trip, times decreasing along a trip, duplicate stop id with different data, duplicate trip id, unknown or ambiguous start/destination, bad time, negative min-transfer, empty network file. Not refused: stops with no trips, a stop twice in a trip (loop route), identical stop names on distinct ids (only a query by that name is refused)
- 1m 07s decision: Risk medium (triage default) accepted; no human confirmation needed beyond that
- 1m 19s tried: missing/unreadable/empty file, malformed line, bad time, unknown start or destination, bad --min-transfer, wrong arg count: one stderr line, exit 2, no traceback
- 1m 19s tried: same trip id twice with different data and same stop id with two names refused; two stops sharing a name both kept (id query works, name query refused as ambiguous); two trips at the same time both usable
- 1m 19s tried: a trip naming an unknown stop, or going back in time, refuses the whole run even when the requested journey does not use it; an unreachable or unknown requested stop always fails
- 1m 19s tried: separate parser and code recompute arrival, each ride's times from the network file, and that every change gap >= min transfer, on seeded generated networks and on the collision inputs
- 1m 19s tried: each 'no journey possible' on generated networks confirmed by a plain brute-force/fixpoint search; and every pair the plain search can serve is not refused; refusal list: no connection, after last bus, change too tight, unknown stop, ambiguous name, malformed file
- 1m 20s tried: readings per input: times HH:MM vs HH:MM:SS vs past-midnight 25:10, stops with or without names, start/destination as id vs name, departure as HH:MM vs HH:MM:SS vs H:MM; generated by code that calls no project code and all served by the program
- 7m 41s found: planner rode a trip from a stop earlier than its boarding stop when departures tie (zero-length rides); oracle test caught wrong arrival times
- 7m 41s fixed: on-trip state records the boarding position; rides only continue from later positions and an earlier boarding replaces a later one
Note: 6 notes were logged within 5 s of each other, so their times show when they were written, not when found.

Example: `python3 -m busplanner {in} A D 08:00`; expected none; output tail:
```

```

Owned cases, designer's, frozen at the first verify (1):
- transfer: in 0b7c328f439b, out b26cd80ca6ed

Hand case transfer, input (first 20 lines):
```
# four stops, three routes; leaving A at 08:00 and wanting D
stop A Central
stop B Market
stop C Hill
stop D Airport
route R1
trip T1 A 08:00 B 08:10 C 08:20
route R2
trip T0 B 08:12 D 08:20
trip T2 B 08:13 D 08:30
route R3
trip T9 A 08:05 D 09:00
```

Hand case transfer, expected output (first 20 lines):
```
arrive 08:30
ride R1 T1 A 08:00 -> B 08:10
change at B
ride R2 T2 B 08:13 -> D 08:30
```
