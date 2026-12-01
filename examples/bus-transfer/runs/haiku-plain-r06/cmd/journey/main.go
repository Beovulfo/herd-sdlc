// Command journey plans the earliest-arrival bus journey between two stops
// in a GTFS feed.
//
//	journey -feed ./city-gtfs -from "Central Station" -to "Harbour" -time 08:30
//
// Exit status: 0 journey found, 1 usage or data error, 2 no journey possible.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"busplanner/gtfs"
	"busplanner/router"
)

func main() {
	os.Exit(run(os.Args[1:], os.Stdout, os.Stderr))
}

func run(args []string, stdout, stderr *os.File) int {
	fs := flag.NewFlagSet("journey", flag.ContinueOnError)
	fs.SetOutput(stderr)
	feedDir := fs.String("feed", "", "GTFS feed directory (required)")
	from := fs.String("from", "", "origin stop name or ID (required)")
	to := fs.String("to", "", "destination stop name or ID (required)")
	date := fs.String("date", "", "travel date, YYYY-MM-DD (default: today)")
	at := fs.String("time", "", "departure time, HH:MM or HH:MM:SS (required; hours may exceed 23)")
	minChange := fs.Int("min-change", 3, "minimum minutes between getting off one bus and boarding the next")
	maxTravel := fs.Duration("max-travel", 24*time.Hour, "how far ahead to search for a journey")
	asJSON := fs.Bool("json", false, "print the journey as JSON")
	if err := fs.Parse(args); err != nil {
		return 1
	}
	if *feedDir == "" || *from == "" || *to == "" || *at == "" {
		fmt.Fprintln(stderr, "usage: journey -feed DIR -from STOP -to STOP -time HH:MM [-date YYYY-MM-DD] [-min-change MIN] [-max-travel DUR]")
		return 1
	}
	if *minChange < 0 {
		fmt.Fprintln(stderr, "error: -min-change must not be negative")
		return 1
	}

	day, err := resolveDate(*date)
	if err != nil {
		fmt.Fprintln(stderr, "error:", err)
		return 1
	}
	secs, err := parseTimeOfDay(*at)
	if err != nil {
		fmt.Fprintln(stderr, "error:", err)
		return 1
	}
	depart := day*86400 + int64(secs)

	feed, err := gtfs.Load(*feedDir)
	if err != nil {
		fmt.Fprintln(stderr, "error loading feed:", err)
		return 1
	}
	for _, w := range feed.Warnings {
		fmt.Fprintln(stderr, "warning:", w)
	}

	o, err := feed.FindStop(*from)
	if err != nil {
		fmt.Fprintln(stderr, "error: origin:", err)
		return 1
	}
	d, err := feed.FindStop(*to)
	if err != nil {
		fmt.Fprintln(stderr, "error: destination:", err)
		return 1
	}

	opt := router.Options{MinChange: int64(*minChange) * 60, MaxTravel: int64(maxTravel.Seconds())}
	planner := router.New(feed)
	j, err := planner.Plan(o, d, depart, opt)
	var nj *router.NoJourneyError
	if errors.As(err, &nj) {
		fmt.Fprintln(stdout, "No journey possible.")
		fmt.Fprintln(stdout, nj.Reason)
		return 2
	}
	if err != nil {
		fmt.Fprintln(stderr, "error:", err)
		return 1
	}

	if *asJSON {
		return printJSON(stdout, stderr, feed, j, day)
	}
	printText(stdout, feed, j, day)
	return 0
}

func resolveDate(s string) (int64, error) {
	if s == "" {
		now := time.Now() // local calendar date
		return gtfs.DayFromDate(int32(now.Year()*10000 + int(now.Month())*100 + now.Day())), nil
	}
	d, err := gtfs.ParseDate(s)
	if err != nil {
		return 0, err
	}
	return gtfs.DayFromDate(d), nil
}

// parseTimeOfDay parses HH:MM or HH:MM:SS into seconds since midnight.
func parseTimeOfDay(s string) (int, error) {
	parts := strings.Split(strings.TrimSpace(s), ":")
	if len(parts) < 2 || len(parts) > 3 {
		return 0, fmt.Errorf("time %q must look like 08:30", s)
	}
	var v [3]int
	for i, p := range parts {
		n, err := strconv.Atoi(p)
		if err != nil || n < 0 {
			return 0, fmt.Errorf("time %q must look like 08:30", s)
		}
		v[i] = n
	}
	if v[1] > 59 || v[2] > 59 {
		return 0, fmt.Errorf("time %q has minutes or seconds above 59", s)
	}
	return v[0]*3600 + v[1]*60 + v[2], nil
}

func printText(w *os.File, feed *gtfs.Feed, j *router.Journey, day int64) {
	ref := day
	total := j.Arrive - j.Depart
	first := j.Depart
	if len(j.Legs) > 0 {
		first = j.Legs[0].Dep
	}
	changes := len(j.Legs) - 1
	fmt.Fprintf(w, "Journey from %s to %s\n", feed.Stops[j.Origin].Name, feed.Stops[j.Destination].Name)
	fmt.Fprintf(w, "Leave %s at %s, arrive %s (%s, %d change(s))\n",
		feed.Stops[j.Origin].Name, router.FormatTime(first, ref), router.FormatTime(j.Arrive, ref),
		fmtDur(total), changes)
	if wait := first - j.Depart; wait > 0 {
		fmt.Fprintf(w, "  (wait %s at the start before the first bus)\n", fmtDur(wait))
	}
	for i, l := range j.Legs {
		fmt.Fprintf(w, "%d. Bus %s: board at %s %s, get off at %s %s\n", i+1,
			feed.RouteLabel(l.Trip),
			feed.Stops[l.From].Name, router.FormatTime(l.Dep, ref),
			feed.Stops[l.To].Name, router.FormatTime(l.Arr, ref))
		if i+1 < len(j.Legs) {
			next := j.Legs[i+1]
			fmt.Fprintf(w, "   change at %s: wait %s, next bus departs %s\n",
				feed.Stops[l.To].Name, fmtDur(next.Dep-l.Arr), router.FormatTime(next.Dep, ref))
		}
	}
}

func fmtDur(sec int64) string {
	m := sec / 60
	if m < 60 {
		return fmt.Sprintf("%d min", m)
	}
	return fmt.Sprintf("%dh %02dmin", m/60, m%60)
}

type jsonLeg struct {
	Route   string `json:"route"`
	TripID  string `json:"trip_id"`
	From    string `json:"from"`
	Departs string `json:"departs"`
	To      string `json:"to"`
	Arrives string `json:"arrives"`
}

func printJSON(w, stderr *os.File, feed *gtfs.Feed, j *router.Journey, ref int64) int {
	type out struct {
		From    string    `json:"from"`
		To      string    `json:"to"`
		Depart  string    `json:"depart"`
		Arrive  string    `json:"arrive"`
		Changes int       `json:"changes"`
		Legs    []jsonLeg `json:"legs"`
	}
	o := out{
		From:    feed.Stops[j.Origin].Name,
		To:      feed.Stops[j.Destination].Name,
		Depart:  router.FormatTime(j.Depart, ref),
		Arrive:  router.FormatTime(j.Arrive, ref),
		Changes: len(j.Legs) - 1,
	}
	for _, l := range j.Legs {
		o.Legs = append(o.Legs, jsonLeg{
			Route:   feed.RouteLabel(l.Trip),
			TripID:  feed.Trips[l.Trip].ID,
			From:    feed.Stops[l.From].Name,
			Departs: router.FormatTime(l.Dep, ref),
			To:      feed.Stops[l.To].Name,
			Arrives: router.FormatTime(l.Arr, ref),
		})
	}
	enc := json.NewEncoder(w)
	enc.SetIndent("", "  ")
	if err := enc.Encode(o); err != nil {
		fmt.Fprintln(stderr, "error:", err)
		return 1
	}
	return 0
}
