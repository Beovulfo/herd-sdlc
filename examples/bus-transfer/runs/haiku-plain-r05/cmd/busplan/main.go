// Command busplan finds the earliest-arrival bus journey between two stops of a
// GTFS feed.
//
//	busplan -gtfs ./feed -from "Central Station" -to "Hospital" -depart "2026-12-01 08:30"
package main

import (
	"errors"
	"flag"
	"fmt"
	"os"
	"sort"
	"time"

	"busplan"
)

func main() {
	gtfsDir := flag.String("gtfs", "", "GTFS feed directory (required)")
	from := flag.String("from", "", "origin: stop_id or stop name (required)")
	to := flag.String("to", "", "destination: stop_id or stop name (required)")
	depart := flag.String("depart", "", `earliest departure: "2006-01-02 15:04" or "15:04" for today (required)`)
	minTransfer := flag.Int("min-transfer", 3, "minutes needed to change between buses")
	window := flag.Int("window", 24, "hours after the departure time to search")
	walkRadius := flag.Float64("walk-radius", 200, "metres: stops this close are linked on foot (0 = off)")
	walkSpeed := flag.Float64("walk-speed", 1.2, "walking speed in metres per second")
	flag.Parse()
	if *gtfsDir == "" || *from == "" || *to == "" || *depart == "" {
		flag.Usage()
		os.Exit(1)
	}

	start := time.Now()
	net, err := busplan.Load(*gtfsDir, busplan.Options{WalkRadiusM: *walkRadius, WalkSpeedMPS: *walkSpeed})
	if err != nil {
		fail(err)
	}
	loadTime := time.Since(start)
	printWarnings(net)

	origin, err := net.FindStops(*from)
	if err != nil {
		fail(fmt.Errorf("origin: %w", err))
	}
	dest, err := net.FindStops(*to)
	if err != nil {
		fail(fmt.Errorf("destination: %w", err))
	}
	when, err := parseDepart(*depart)
	if err != nil {
		fail(err)
	}
	loc := when.Location()
	q := busplan.Query{
		Origin:      origin,
		Destination: dest,
		Date:        time.Date(when.Year(), when.Month(), when.Day(), 0, 0, 0, 0, loc),
		Depart:      when.Hour()*3600 + when.Minute()*60 + when.Second(),
		MinTransfer: *minTransfer * 60,
		Window:      *window * 3600,
	}

	pl := net.NewPlanner()
	qStart := time.Now()
	j, err := pl.Plan(q)
	queryTime := time.Since(qStart)
	st := net.Stats()
	fmt.Fprintf(os.Stderr, "loaded %d stops, %d runs, %d connections, %d footpaths in %v; planned in %v\n",
		st.Stops, st.Runs, st.Connections, st.Footpaths, loadTime.Round(time.Millisecond), queryTime.Round(time.Microsecond))

	var nj *busplan.NoJourneyError
	if errors.As(err, &nj) {
		fmt.Println(nj.Reason)
		os.Exit(2)
	}
	if err != nil {
		fail(err)
	}
	printJourney(j, *from, *to)
}

func parseDepart(s string) (time.Time, error) {
	loc := time.Local
	for _, layout := range []string{"2006-01-02 15:04:05", "2006-01-02 15:04"} {
		if t, err := time.ParseInLocation(layout, s, loc); err == nil {
			return t, nil
		}
	}
	if t, err := time.ParseInLocation("15:04", s, loc); err == nil {
		now := time.Now().In(loc)
		return time.Date(now.Year(), now.Month(), now.Day(), t.Hour(), t.Minute(), 0, 0, loc), nil
	}
	return time.Time{}, fmt.Errorf("cannot parse departure %q (use \"2006-01-02 15:04\" or \"15:04\")", s)
}

func printWarnings(net *busplan.Network) {
	keys := make([]string, 0, len(net.Warnings))
	for k := range net.Warnings {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	for _, k := range keys {
		fmt.Fprintf(os.Stderr, "warning: %s (%d)\n", k, net.Warnings[k])
	}
}

func printJourney(j *busplan.Journey, from, to string) {
	fmt.Printf("Journey from %s to %s, leaving no earlier than %s on %s\n",
		from, to, busplan.FormatClock(j.Depart), j.Date.Format("2006-01-02"))
	for i, l := range j.Legs {
		if l.Walk {
			fmt.Printf("  %2d. walk  %s %s -> %s %s\n", i+1, l.FromStop, busplan.FormatClock(l.Dep), l.ToStop, busplan.FormatClock(l.Arr))
			continue
		}
		fmt.Printf("  %2d. bus %s to %s (trip %s): %s %s -> %s %s\n",
			i+1, l.Route, l.Headsign, l.Trip, l.FromStop, busplan.FormatClock(l.Dep), l.ToStop, busplan.FormatClock(l.Arr))
		if l.Wait > 0 {
			fmt.Printf("      waited %d min at %s\n", l.Wait/60, l.FromStop)
		}
	}
	dur := j.Arrive - j.Depart
	fmt.Printf("Arrive %s at %s (%d min, %d change(s))\n",
		busplan.FormatClock(j.Arrive), legsEnd(j), dur/60, j.Transfers)
}

func legsEnd(j *busplan.Journey) string {
	if len(j.Legs) == 0 {
		return "origin"
	}
	return j.Legs[len(j.Legs)-1].ToStop
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "error:", err)
	os.Exit(1)
}
