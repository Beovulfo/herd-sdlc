# busplanner

Earliest-arrival journey planner for bus networks in GTFS format.

Given a start stop, a destination and a departure time, it finds the journey
that arrives earliest, lists the buses to take and where to change, and says
clearly when no journey is possible.

## Usage

```sh
go build -o busplan ./cmd/busplan

./busplan -feed ./gtfs -from "Central Station" -to "Harbour" -depart "2026-12-01 08:30"
./busplan -feed ./gtfs -from S1 -to S42 -depart 08:30 -min-change 2m -timing
```

- `-from` / `-to`: a `stop_id`, or a stop name (case-insensitive). A name
  matches every stop with that name, so all platforms of one place can be used.
  A partial name is accepted only if it matches stops with a single name.
- `-depart`: `"2026-12-01 08:30"`, or `"08:30"` for today.
- `-min-change`: minimum time between getting off one bus and boarding another
  (default 3m).
- `-max-journey`: the journey must arrive within this time of departing
  (default 24h).
- Exit status 0 for a journey, 3 when no journey is possible (with the reason),
  1 for input or feed errors.

Sample output:

```
Depart 2026-12-01 08:30 from Central Station, arrive 2026-12-01 09:20 (50 min, 2 bus(es), 1 change(s))
 1. Bus 12 (trip R12-0830): board 08:30 at Central Station, get off at 08:41 Market Square (1 stop later)
   change at Market Square: 19 min wait (need at least 3 min)
 2. Bus 7 (trip R7-0900): board 09:00 at Market Square, get off at 09:20 Harbour (1 stop later)
```

A sample feed is in `examples/sample-gtfs`.

## Input

A standard GTFS directory:

| File | Used for |
|---|---|
| `stops.txt` (required) | stops |
| `trips.txt` (required) | bus runs and their route and service |
| `stop_times.txt` (required) | stop sequence and times |
| `calendar.txt` and/or `calendar_dates.txt` (one required) | which days each service runs |
| `routes.txt` (optional) | route names for display |
| `frequencies.txt` (optional) | headway-based services, expanded into concrete runs |

Times may exceed 24:00:00 (trips after midnight). Empty intermediate times are
interpolated. Times that go backwards are clamped. Row-level problems (unknown
ids, bad times) are skipped and counted in the warnings printed to stderr.

## Method

The planner uses the **Connection Scan Algorithm** (Dibbelt, Pajor, Strasser,
Wagner, 2013). Every hop of every bus run is a connection. Connections are
sorted by time of day once, at load time. A query merges the connections from
the day before departure through the last day of the window, in time order,
starting at the departure time. It stops as soon as no later connection can
improve the best arrival.

- **Exact** for earliest arrival with a fixed minimum change time. Changing
  bus at a stop needs `arrival + min-change <= departure`. Staying on the same
  bus needs no change time.
- **Scales with the buses in the time window**, not the size of the network.
  Memory is one connection record per hop, plus per-query scratch arrays that
  the planner reuses.
- **Not a search over all times**: one scan answers one departure time.

Failure messages distinguish:
- stops in separate parts of the network (no route connects them on any day);
- no bus leaves the start on or after the departure time within 14 days;
- buses leave, but no sequence of buses arrives within `-max-journey` with the
  required change times (the message gives the next departure from the start).

## Performance

Measured on this machine (Apple silicon, Go 1.22), with a generated network of
3,000 stops, 600 routes with 25 stops each, and a bus every 10 minutes from
05:00 to 23:00 in both directions. That is 129,600 bus runs and 3.1 million
connections:

- load and index: about 0.8 s;
- query: about 1.3 ms on average, over 200 random pairs of stops.

Reproduce with `BUSPLAN_SYNTH=1 go test -run TestSyntheticCity -v`.

## Limitations

- **Changes happen at the same stop only.** Walking between different stops
  (for example two platforms with the same name) is not modelled, so such
  transfers are not used. Support for GTFS `transfers.txt` would be the next
  addition.
- **Earliest arrival only.** Ties are not broken by number of changes, and
  there is no latest-departure or "arrive by" mode.
- **Times are naive local time.** GTFS service-day times are used as given. There
  is no daylight-saving or time-zone handling.
- A `Planner` is not safe for concurrent use. Create one per goroutine. A
  `Timetable` can be shared.
- Live updates (`stop_times` changes or `realtime` feeds) are not supported.

## Library

```go
tt, err := busplanner.Load("./gtfs")
src, _ := tt.FindStops("Central Station")
dst, _ := tt.FindStops("Harbour")
t, _ := busplanner.ParseDeparture("2026-12-01 08:30", time.Now())

p := busplanner.NewPlanner(tt, busplanner.DefaultMinChange, busplanner.DefaultMaxJourney)
j, err := p.Plan(src, dst, t)
var nj *busplanner.NoJourneyError
if errors.As(err, &nj) {
    // nj.Reason explains why
}
```

## Tests

```sh
go test ./...
```

The main test generates 400 random feeds (multiple services, calendar
exceptions, overnight trips, repeated stops, missing times) and checks every
answer against an independent, slow reference implementation. It also checks
the minimum change time, the reasons for no journey, frequency expansion, and
overnight trips.
