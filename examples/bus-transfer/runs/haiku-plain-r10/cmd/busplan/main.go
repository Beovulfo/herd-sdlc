// Command busplan finds the earliest-arriving bus journey between two stops of a GTFS feed.
package main

import (
	"flag"
	"fmt"
	"os"
	"time"

	"busplanner/planner"
)

func fail(format string, a ...any) {
	fmt.Fprintf(os.Stderr, "busplan: "+format+"\n", a...)
	os.Exit(2)
}

func main() {
	gtfsDir := flag.String("gtfs", "", "directory with an unzipped GTFS feed (required)")
	from := flag.String("from", "", "start stop: stop_id or stop name")
	to := flag.String("to", "", "destination stop: stop_id or stop name")
	depart := flag.String("depart", "", "earliest departure time, HH:MM or HH:MM:SS (required with -from/-to)")
	date := flag.String("date", "", "service date, YYYY-MM-DD (default: today)")
	minChange := flag.Duration("min-change", 3*time.Minute, "minimum time needed to change buses")
	days := flag.Int("days", 2, "how many further service days to search if the journey is not on the date")
	maxWalk := flag.Float64("max-walk", 400, "stops this many metres apart are linked by walking (0 = no walking)")
	walkSpeed := flag.Float64("walk-speed", 1.2, "walking speed in metres per second")
	find := flag.String("find", "", "list stops whose name contains this text, then exit")
	flag.Parse()

	if *gtfsDir == "" {
		fail("-gtfs is required")
	}
	if *minChange < time.Second {
		fail("-min-change must be at least 1s")
	}

	start := time.Now()
	net, rep, err := planner.LoadGTFS(*gtfsDir, planner.BuildOptions{MaxWalkMeters: *maxWalk, WalkSpeed: *walkSpeed})
	if err != nil {
		fail("%v", err)
	}
	fmt.Fprintf(os.Stderr, "loaded %d stops, %d trips, %d connections in %v\n",
		rep.Stops, rep.Trips, rep.Connections, time.Since(start).Round(time.Millisecond))
	if rep.SkippedTrips > 0 {
		fmt.Fprintf(os.Stderr, "warning: %d trip(s) skipped because of bad data\n", rep.SkippedTrips)
	}
	for _, w := range rep.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}

	if *find != "" {
		for _, s := range net.FindStops(*find) {
			fmt.Printf("%s\t%s\n", net.Stops[s].ID, net.Stops[s].Name)
		}
		return
	}

	if *from == "" || *to == "" || *depart == "" {
		fail("need -from, -to and -depart (or -find to search stops)")
	}
	fromIdx, err := net.ResolveStop(*from)
	if err != nil {
		fail("from: %v", err)
	}
	toIdx, err := net.ResolveStop(*to)
	if err != nil {
		fail("to: %v", err)
	}
	dep, err := planner.ParseClock(*depart)
	if err != nil {
		fail("%v", err)
	}
	day := planner.Today()
	if *date != "" {
		if day, err = planner.ParseDate(*date); err != nil {
			fail("%v", err)
		}
	}

	t0 := time.Now()
	res, err := planner.NewSearcher(net).Earliest(planner.Query{
		From:      fromIdx,
		To:        toIdx,
		Date:      day,
		Depart:    dep,
		MinChange: int32(minChange.Seconds()),
		DaysAhead: *days,
	})
	if err != nil {
		fail("%v", err)
	}
	fmt.Print(res.Format())
	fmt.Fprintf(os.Stderr, "(searched in %v)\n", time.Since(t0).Round(time.Microsecond))
	if !res.Found {
		os.Exit(1)
	}
}
