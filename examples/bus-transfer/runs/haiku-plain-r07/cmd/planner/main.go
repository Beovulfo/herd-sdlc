// Command planner finds the earliest-arrival bus journey between two stops
// in a GTFS timetable.
//
//	planner -feed ./gtfs -from "Central Station" -to "Hospital" -depart 08:30
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"strings"
	"time"

	"busplanner/internal/gtfs"
	"busplanner/internal/planner"
	"busplanner/internal/timetable"
)

const exitNoJourney = 2

func main() {
	feedDir := flag.String("feed", "", "directory with the GTFS text files")
	from := flag.String("from", "", "origin: stop name or stop_id")
	to := flag.String("to", "", "destination: stop name or stop_id")
	depart := flag.String("depart", "", `earliest departure: "HH:MM" (on -date) or "YYYY-MM-DD HH:MM"`)
	date := flag.String("date", "", `service date "YYYY-MM-DD" for -depart HH:MM (default: today in the feed's time zone)`)
	minChange := flag.Duration("min-change", 3*time.Minute, "minimum time between getting off one bus and boarding the next")
	window := flag.Duration("window", 24*time.Hour, "search window: the journey must depart within this time after -depart")
	find := flag.String("find", "", "list served stops whose name contains this text, then exit")
	asJSON := flag.Bool("json", false, "print the journey as JSON")
	flag.Parse()

	if *feedDir == "" {
		fail(1, "-feed is required")
	}
	start := time.Now()
	feed, rep, err := gtfs.Load(*feedDir)
	if err != nil {
		fail(1, err.Error())
	}
	ix := timetable.NewIndex(feed)
	fmt.Fprintf(os.Stderr, "loaded %d stops, %d routes, %d trips, %d stop times in %v\n",
		rep.Stops, rep.Routes, rep.Trips, rep.StopTimes, time.Since(start).Round(time.Millisecond))
	for _, w := range rep.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}
	if rep.WarningCount > len(rep.Warnings) {
		fmt.Fprintf(os.Stderr, "warning: %d more not shown\n", rep.WarningCount-len(rep.Warnings))
	}

	if *find != "" {
		for _, s := range ix.Search(*find, 100) {
			fmt.Printf("%-16s %s\n", feed.StopIDs[s], feed.StopNames[s])
		}
		return
	}

	if *from == "" || *to == "" {
		fail(1, "-from and -to are required (use -find to look up stop names)")
	}
	departAt, err := parseDepart(*depart, *date, feed.Location)
	if err != nil {
		fail(1, err.Error())
	}
	origin, err := ix.Resolve(*from)
	if err != nil {
		fail(1, "origin: "+err.Error())
	}
	dest, err := ix.Resolve(*to)
	if err != nil {
		fail(1, "destination: "+err.Error())
	}

	qStart := time.Now()
	j, err := planner.Plan(ix, planner.Request{
		From:      origin,
		To:        dest,
		Depart:    departAt.Unix(),
		MinChange: int64(minChange.Seconds()),
		Horizon:   int64(window.Seconds()),
	})
	elapsed := time.Since(qStart)
	if err != nil {
		if errors.Is(err, planner.ErrNoJourney) {
			fmt.Println(err)
			os.Exit(exitNoJourney)
		}
		fail(1, err.Error())
	}
	if *asJSON {
		printJSON(feed, j)
	} else {
		printText(feed, j, *minChange)
	}
	fmt.Fprintf(os.Stderr, "searched in %v\n", elapsed.Round(time.Microsecond))
}

func parseDepart(clock, date string, loc *time.Location) (time.Time, error) {
	clock = strings.TrimSpace(clock)
	if clock == "" {
		return time.Time{}, errors.New("-depart is required")
	}
	const layout = "2006-01-02 15:04"
	if strings.Contains(clock, " ") {
		t, err := time.ParseInLocation(layout, clock, loc)
		if err != nil {
			return time.Time{}, fmt.Errorf("bad -depart %q: use \"YYYY-MM-DD HH:MM\" or \"HH:MM\"", clock)
		}
		return t, nil
	}
	if date == "" {
		date = time.Now().In(loc).Format("2006-01-02")
	}
	t, err := time.ParseInLocation(layout, date+" "+clock, loc)
	if err != nil {
		return time.Time{}, fmt.Errorf("bad -depart %q or -date %q: use HH:MM and YYYY-MM-DD", clock, date)
	}
	return t, nil
}

func printText(f *gtfs.Feed, j *planner.Journey, minChange time.Duration) {
	loc := f.Location
	at := func(t int64) string { return time.Unix(t, 0).In(loc).Format("15:04") }
	last := j.Legs[len(j.Legs)-1]
	first := j.Legs[0]
	fmt.Printf("From %s to %s\n", f.StopNames[first.From], f.StopNames[last.To])
	fmt.Printf("Leave %s, arrive %s (%s, %d change(s))\n\n",
		at(j.Depart), at(j.Arrive), mins(j.Arrive-j.Depart), len(j.Legs)-1)
	for i, l := range j.Legs {
		if i > 0 {
			wait := l.Dep - j.Legs[i-1].Arr
			fmt.Printf("   change at %s: %s to change buses (min %d min)\n",
				f.StopNames[l.From], mins(wait), int(minChange/time.Minute))
		}
		fmt.Printf("%d. %s  [trip %s]\n", i+1, routeName(f, l.Trip), f.Trips[l.Trip].ID)
		fmt.Printf("   board  %-32s %s\n", f.StopNames[l.From], at(l.Dep))
		fmt.Printf("   alight %-32s %s\n", f.StopNames[l.To], at(l.Arr))
	}
}

type jsonLeg struct {
	Route  string `json:"route"`
	Trip   string `json:"trip"`
	From   string `json:"from"`
	FromID string `json:"from_id"`
	Board  string `json:"board"`
	To     string `json:"to"`
	ToID   string `json:"to_id"`
	Alight string `json:"alight"`
}

type jsonJourney struct {
	Depart  string    `json:"depart"`
	Arrive  string    `json:"arrive"`
	Changes int       `json:"changes"`
	Legs    []jsonLeg `json:"legs"`
}

func printJSON(f *gtfs.Feed, j *planner.Journey) {
	iso := func(t int64) string { return time.Unix(t, 0).In(f.Location).Format(time.RFC3339) }
	out := jsonJourney{Depart: iso(j.Depart), Arrive: iso(j.Arrive), Changes: len(j.Legs) - 1}
	for _, l := range j.Legs {
		out.Legs = append(out.Legs, jsonLeg{
			Route:  routeName(f, l.Trip),
			Trip:   f.Trips[l.Trip].ID,
			From:   f.StopNames[l.From],
			FromID: f.StopIDs[l.From],
			Board:  iso(l.Dep),
			To:     f.StopNames[l.To],
			ToID:   f.StopIDs[l.To],
			Alight: iso(l.Arr),
		})
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	_ = enc.Encode(out)
}

func routeName(f *gtfs.Feed, trip int32) string {
	r := f.Routes[f.Trips[trip].Route]
	switch {
	case r.ShortName != "" && r.LongName != "":
		return r.ShortName + " " + r.LongName
	case r.ShortName != "":
		return r.ShortName
	default:
		return r.LongName
	}
}

func mins(sec int64) string {
	if sec%60 == 0 {
		return fmt.Sprintf("%d min", sec/60)
	}
	return fmt.Sprintf("%dm%02ds", sec/60, sec%60)
}

func fail(code int, msg string) {
	fmt.Fprintln(os.Stderr, "error:", msg)
	os.Exit(code)
}
