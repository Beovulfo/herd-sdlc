// Command busplan finds the earliest-arrival bus journey between two stops of
// a GTFS feed.
//
//	busplan -feed ./gtfs -from "Central Station" -to "Harbour" -depart "2026-12-01 08:30"
package main

import (
	"errors"
	"flag"
	"fmt"
	"os"
	"time"

	busplanner "busplanner"
)

func main() {
	feed := flag.String("feed", "", "GTFS feed directory")
	from := flag.String("from", "", "start: stop_id or stop name")
	to := flag.String("to", "", "destination: stop_id or stop name")
	depart := flag.String("depart", "", `earliest departure: "2026-12-01 08:30" or "08:30" (today)`)
	minChange := flag.Duration("min-change", busplanner.DefaultMinChange, "minimum time to change between buses")
	maxJourney := flag.Duration("max-journey", busplanner.DefaultMaxJourney, "longest journey to consider, measured from departure")
	timing := flag.Bool("timing", false, "print load and query timings to stderr")
	flag.Parse()

	if *feed == "" || *from == "" || *to == "" || *depart == "" {
		flag.Usage()
		os.Exit(2)
	}

	loadStart := time.Now()
	tt, err := busplanner.Load(*feed)
	if err != nil {
		fail(1, "loading feed: %v", err)
	}
	loadTime := time.Since(loadStart)
	for _, w := range tt.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}

	src, err := tt.FindStops(*from)
	if err != nil {
		fail(1, "start: %v", err)
	}
	dst, err := tt.FindStops(*to)
	if err != nil {
		fail(1, "destination: %v", err)
	}
	t, err := busplanner.ParseDeparture(*depart, time.Now())
	if err != nil {
		fail(1, "%v", err)
	}

	p := busplanner.NewPlanner(tt, *minChange, *maxJourney)
	queryStart := time.Now()
	j, err := p.Plan(src, dst, t)
	queryTime := time.Since(queryStart)

	if *timing {
		fmt.Fprintf(os.Stderr, "load %v (%d stops, %d bus runs); query %v\n",
			loadTime.Round(time.Millisecond), len(tt.Stops), len(tt.Trips), queryTime.Round(time.Microsecond))
	}

	var nj *busplanner.NoJourneyError
	if errors.As(err, &nj) {
		fmt.Println("No journey possible.")
		fmt.Println(nj.Reason)
		os.Exit(3)
	}
	if err != nil {
		fail(1, "%v", err)
	}
	printJourney(tt, j, *minChange)
}

func printJourney(tt *busplanner.Timetable, j *busplanner.Journey, minChange time.Duration) {
	name := func(s int32) string { return tt.Stops[s].Name }
	buses := len(j.Rides)
	changes := len(j.Changes)
	fmt.Printf("Depart %s from %s, arrive %s (%d min, %d bus(es), %d change(s))\n",
		busplanner.FormatTime(j.Depart), name(j.Rides[0].Visits[0].Stop),
		busplanner.FormatTime(j.Arrive), (j.Arrive-j.Depart)/60, buses, changes)
	for i, r := range j.Rides {
		if i > 0 {
			c := j.Changes[i-1]
			fmt.Printf("   change at %s: %d min wait (need at least %d min)\n",
				name(c.Stop), (c.Depart-c.Arrive)/60, int64(minChange/time.Minute))
		}
		first := r.Visits[0]
		last := r.Visits[len(r.Visits)-1]
		hops := len(r.Visits) - 1
		plural := "s"
		if hops == 1 {
			plural = ""
		}
		fmt.Printf("%2d. Bus %s (trip %s): board %s at %s, get off at %s %s (%d stop%s later)\n",
			i+1, r.Route, r.TripID, busplanner.FormatClock(first.Dep), name(first.Stop),
			busplanner.FormatClock(last.Arr), name(last.Stop), hops, plural)
	}
}

func fail(code int, format string, args ...any) {
	fmt.Fprintf(os.Stderr, "error: "+format+"\n", args...)
	os.Exit(code)
}
