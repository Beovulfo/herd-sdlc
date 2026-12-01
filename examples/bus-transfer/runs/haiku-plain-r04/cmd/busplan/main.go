// Command busplan finds the earliest-arrival bus journey between two stops of
// a GTFS feed.
//
//	busplan -feed ./feed -from "Central" -to "Hospital" -date 2026-12-02 -time 08:30
package main

import (
	"errors"
	"flag"
	"fmt"
	"os"
	"time"

	"busplan/internal/gtfs"
	"busplan/internal/journey"
)

func main() {
	feedDir := flag.String("feed", "", "directory with the GTFS text files")
	from := flag.String("from", "", "start: stop_id or stop name")
	to := flag.String("to", "", "destination: stop_id or stop name")
	date := flag.String("date", "", "service date, YYYY-MM-DD (default: today)")
	at := flag.String("time", "", "earliest departure, HH:MM or HH:MM:SS (default: now)")
	minChange := flag.Duration("min-change", 3*time.Minute, "minimum time between getting off one bus and boarding the next")
	flag.Parse()

	if *feedDir == "" || *from == "" || *to == "" {
		flag.Usage()
		os.Exit(2)
	}
	if *minChange < 0 || *minChange%time.Second != 0 {
		fail(2, "-min-change must be a whole number of seconds, not negative")
	}

	now := time.Now()
	day := now
	if *date != "" {
		d, err := time.ParseInLocation("2006-01-02", *date, time.Local)
		if err != nil {
			fail(2, "bad -date: %v", err)
		}
		day = d
	}
	depart := int32(now.Hour()*3600 + now.Minute()*60 + now.Second())
	if *at != "" {
		t, err := gtfs.ParseTime(*at)
		if err != nil || t == gtfs.NoTime {
			fail(2, "bad -time %q: want HH:MM or HH:MM:SS", *at)
		}
		depart = t
	}

	loadStart := time.Now()
	feed, err := gtfs.Load(*feedDir)
	if err != nil {
		fail(1, "reading feed: %v", err)
	}
	tt := journey.Build(feed)
	loadTime := time.Since(loadStart)

	origins, err := tt.FindStops(*from)
	if err != nil {
		fail(2, "start: %v", err)
	}
	dests, err := tt.FindStops(*to)
	if err != nil {
		fail(2, "destination: %v", err)
	}

	planStart := time.Now()
	j, err := journey.NewPlanner(tt).Plan(journey.Request{
		Origins:      origins,
		Destinations: dests,
		FromName:     *from,
		ToName:       *to,
		Date:         journey.DateKey(day),
		Depart:       depart,
		MinTransfer:  int32(minChange.Seconds()),
	})
	planTime := time.Since(planStart)

	var je *journey.Error
	if errors.As(err, &je) {
		fmt.Println(je.Message)
		os.Exit(1)
	}
	if err != nil {
		fail(1, "%v", err)
	}
	printJourney(j, day, *from, *to)
	fmt.Fprintf(os.Stderr, "feed read in %v, %d connections; journey planned in %v\n",
		loadTime.Round(time.Millisecond), len(tt.Conns), planTime.Round(time.Microsecond))
}

func printJourney(j *journey.Journey, day time.Time, from, to string) {
	fmt.Printf("Journey from %s to %s on %s\n", from, to, day.Format("2006-01-02"))
	fmt.Printf("Leave %s, arrive %s (%d min, %d bus(es), %d change(s))\n\n",
		journey.FormatTime(j.Departure), journey.FormatTime(j.Arrival),
		(j.Arrival-j.Departure)/60, len(j.Legs), j.Changes())
	for i, l := range j.Legs {
		fmt.Printf("%d. Bus %s towards %s\n", i+1, l.Route, l.Headsign)
		fmt.Printf("   %s %s  ->  %s %s  (%s)\n",
			journey.FormatTime(l.Dep), l.From, journey.FormatTime(l.Arr), l.To, stopsText(l.Stops))
		if i+1 < len(j.Legs) {
			wait := j.Legs[i+1].Dep - l.Arr
			fmt.Printf("   change at %s, waiting %d min\n\n", l.To, wait/60)
		}
	}
}

func fail(code int, format string, args ...any) {
	fmt.Fprintf(os.Stderr, "busplan: "+format+"\n", args...)
	os.Exit(code)
}

func stopsText(n int) string {
	if n == 1 {
		return "1 stop"
	}
	return fmt.Sprintf("%d stops", n)
}
