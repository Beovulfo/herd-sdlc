# busplan

Earliest-arrival journey planner for bus networks in GTFS format.

Given a start stop, a destination and a departure time, it finds the journey
that arrives earliest, listing the buses to take and where to change. Every
change needs at least `-min-transfer` minutes (default 3). If no journey exists,
it says why.

## Usage

```sh
go build -o busplan ./cmd/busplan

./busplan -gtfs ./feed -from "Central Station" -to "Hospital" -depart "2026-12-01 08:30"
```

- `-from` / `-to`: a stop_id, or a stop name (case-insensitive). A name shared by
  several platforms uses all of them.
- `-depart`: `"2006-01-02 15:04"`, or `"15:04"` for today.
- `-min-transfer` minutes, `-window` hours to search, `-walk-radius` metres
  (stops this close are linked on foot; 0 turns this off), `-walk-speed` m/s.

Exit codes: 0 journey found, 2 no journey (reason printed), 1 error.

## Input

Standard GTFS. Required: `stops.txt`, `routes.txt`, `trips.txt`,
`stop_times.txt`. Optional: `calendar.txt`, `calendar_dates.txt`,
`frequencies.txt`, `transfers.txt`.

Handled: service calendars and exceptions, times past midnight (`25:10:00`),
missing intermediate times (interpolated), frequency-based trips (expanded per
headway), and walking transfers from `transfers.txt` and from stop coordinates.
Records that cannot be used are skipped and counted, with a warning on stderr.

## Method

The planner uses the Connection Scan Algorithm. Every bus movement between
consecutive stops is a connection. Connections are scanned in time order over
four service days (the day before to two days after), so trips that run past
midnight are included. Walking transfers are relaxed when arrivals improve.

A bus can be boarded at a stop only if the passenger arrived at least
`min-transfer` earlier, or if the passenger started the journey there (or walked
there from the start). Once on a bus, the passenger stays on it.

Preprocessing is done once in `Load`. Each query reuses a `Planner` with
preallocated scratch memory. On a synthetic network of 5,000 stops and 20,000
runs (about 100k connections), a query takes about 0.5 ms.

## Library

```go
net, _ := busplan.Load("feed/", busplan.Options{WalkRadiusM: 200})
o, _ := net.FindStops("Central Station")
d, _ := net.FindStops("Hospital")
j, err := net.NewPlanner().Plan(busplan.Query{
    Origin: o, Destination: d,
    Date:   time.Date(2026, 12, 1, 0, 0, 0, 0, time.Local),
    Depart: 8*3600 + 30*60, MinTransfer: 180, Window: 24 * 3600,
})
```

## Tests

```sh
go test ./...
go test -bench . -run xxx
```
