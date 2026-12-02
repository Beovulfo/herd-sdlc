# busplan: earliest-arrival bus journeys from GTFS

Given a GTFS feed (stops, routes, trips, stop times, calendars), a start stop, a
destination and a departure time, `busplan` finds the journey that arrives
earliest. It lists the buses to take and where to change, and says clearly when
no journey exists and why.

It uses the Connection Scan Algorithm (Dibbelt et al., 2013). There is no
precomputation step, so it works on any feed size and any timetable shape
(irregular headways, overnight trips, calendar exceptions).

## Usage

```sh
go build -o busplan ./cmd/busplan

# Find stop names or ids first
./busplan -gtfs ./feed -find "central"

# Journey on a given date, leaving no earlier than 08:30
./busplan -gtfs ./feed -from "Main Street" -to "Harbour" -depart 08:30 -date 2026-12-01

# Options
#   -min-change 3m      minimum time to change buses (default 3 minutes)
#   -days 2             also search this many later service days (default 2)
#   -max-walk 400       stops this many metres apart can be walked between (0 = off)
#   -walk-speed 1.2     walking speed in m/s
```

Exit status is 0 when a journey is found, 1 when none exists, and 2 on bad input.

Stops can be given by `stop_id` or by name. Names are matched case-insensitively.
If a name matches several stops, the tool lists them so you can pick one by id.

## Library use

```go
net, report, err := planner.LoadGTFS("./feed", planner.DefaultBuildOptions())
s := planner.NewSearcher(net) // one Searcher per goroutine
from, _ := net.ResolveStop("Main Street")
to, _ := net.ResolveStop("Harbour")
dep, _ := planner.ParseClock("08:30")
res, err := s.Earliest(planner.Query{
    From: from, To: to, Date: planner.Today(), Depart: dep,
    MinChange: 180, DaysAhead: 2,
})
fmt.Print(res.Format())
```

## Rules the planner applies

- **Change time.** After getting off a bus at time *t*, you can board the next
  bus at *t* + `MinChange` or later. Staying on the same bus never needs a change.
- **Walking.** Stops within `MaxWalkMeters` of each other are linked by a walk
  at `WalkSpeed`. A walk after a bus also counts as a change, so it needs the
  change time too. Walking from the start stop does not.
- **Start.** You can board at the start stop from the departure time onward.
- **Service days.** A trip runs on a date if its service is in `calendar.txt`
  for that date, after applying `calendar_dates.txt` additions and removals.
  Times past midnight (for example `25:10:00`) belong to the service day they
  started on.
- **Pickup and drop-off.** `pickup_type=1` and `drop_off_type=1` are honoured.
- **Earliest arrival.** The result is the earliest arrival the timetable allows
  under these rules. Among equal arrivals, fewer changes is not guaranteed.

## When there is no journey

The message says which of these applies:

1. The two stops are not linked by any bus line or walk, whatever the timetable.
2. No bus can be caught from the start stop (or a stop within walking distance)
   on the date or the following service days.
3. The network connects the stops, but no sequence of buses arrives in time,
   given the change time.

## Data handling

Problems in a trip (unknown route, service or stop, bad or non-monotone times)
cause that trip to be skipped, not the whole load. The load report counts the
skipped trips and lists the first few reasons. Missing times in the middle of
a trip are interpolated. A trip whose first or last stop has no time is skipped.

## Performance

Measured on the test machine (Apple silicon, Go 1.22):

- A 100 x 100 stop grid with 38,400 trips and 3.8 million connections: about
  51 ms for a corner-to-corner query over two service days.
- Cost is roughly proportional to the connections scanned before the destination
  is settled. Most queries scan far fewer than all connections.

Run the checks with:

```sh
go test ./...
go test -run xxx -bench . ./planner
```

## Limitations

- Frequency-based trips (`frequencies.txt`) are not read. Expand them into
  explicit trips first.
- `transfers.txt` is not read. Walking links come from stop coordinates only.
- Footpaths are one hop: a walk cannot be followed by a second walk.
- Real-time updates are not used. This plans on the published timetable.
- Fares, accessibility and bike or vehicle rules are not modelled.
- Walking distance uses an equirectangular approximation, which is accurate
  within a city but not across very large areas.
