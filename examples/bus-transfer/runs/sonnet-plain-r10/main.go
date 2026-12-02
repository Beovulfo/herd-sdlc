package main

import (
	"bufio"
	"encoding/csv"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"slices"
	"strings"
	"time"
)

// FindStops resolves a stop id or exact name (a station means all its platforms).
func (n *Network) FindStops(q string) ([]int32, error) {
	var matches []int32
	if i, ok := n.stopIndex[q]; ok {
		matches = []int32{i}
	} else {
		for i, s := range n.Stops {
			if strings.EqualFold(s.Name, q) {
				matches = append(matches, int32(i))
			}
		}
		// A station and its own platforms sharing a name count as the station.
		for _, m := range matches {
			if s := n.Stops[m]; s.Station && !slices.ContainsFunc(matches, func(o int32) bool { return o != m && n.Stops[o].Parent != s.ID }) {
				matches = []int32{m}
				break
			}
		}
	}
	if len(matches) == 1 {
		s := n.Stops[matches[0]]
		if !s.Station {
			return matches, nil
		}
		var out []int32
		for i, c := range n.Stops {
			if c.Parent == s.ID {
				out = append(out, int32(i))
			}
		}
		if len(out) == 0 {
			return matches, nil
		}
		return out, nil
	}
	msg := fmt.Sprintf("unknown stop %q", q)
	if len(matches) > 1 {
		msg = fmt.Sprintf("%q matches %d stops, use a stop id", q, len(matches))
	} else {
		low := strings.ToLower(q)
		for i, s := range n.Stops {
			if low != "" && strings.Contains(strings.ToLower(s.Name), low) {
				matches = append(matches, int32(i))
			}
		}
		if len(matches) > 0 {
			msg += ", did you mean:"
		}
	}
	for i, m := range matches {
		if i == 10 {
			msg += "\n  ..."
			break
		}
		msg += fmt.Sprintf("\n  %s  %s", n.Stops[m].ID, n.Stops[m].Name)
	}
	return nil, errors.New(msg)
}

func clock(t int32) string {
	d := t / day
	t %= day
	s := fmt.Sprintf("%02d:%02d", t/3600, t/60%60)
	if t%60 != 0 {
		s += fmt.Sprintf(":%02d", t%60)
	}
	if d > 0 {
		s += fmt.Sprintf(" (+%dd)", d)
	}
	return s
}

func (n *Network) name(i int32) string {
	s := n.Stops[i]
	if s.Name == "" {
		return s.ID
	}
	return fmt.Sprintf("%s [%s]", s.Name, s.ID)
}

func (n *Network) describe(w io.Writer, j *Journey, depart int32) {
	if len(j.Legs) == 0 {
		fmt.Fprintln(w, "You are already at your destination.")
		return
	}
	buses := 0
	for _, l := range j.Legs {
		if l.Trip != nil {
			buses++
		}
	}
	fmt.Fprintf(w, "Arrive %s (%d min after %s), %d bus(es), %d change(s)\n",
		clock(j.Arrive), (j.Arrive-depart+59)/60, clock(depart), buses, max(buses-1, 0))
	ridden := false
	var free int32 // when the passenger got off the previous bus
	for _, l := range j.Legs {
		if l.Trip == nil {
			fmt.Fprintf(w, "  walk  %s -> %s (%d min)\n", n.name(l.From), n.name(l.To), (l.Arr-l.Dep+59)/60)
			continue
		}
		if ridden {
			fmt.Fprintf(w, "  change: %d min before the next bus leaves\n", (l.Dep-free)/60)
		}
		head, note := "", ""
		if l.Trip.Headsign != "" {
			head = " towards " + l.Trip.Headsign
		}
		if l.Trip.Approx {
			note = "  (frequency service: times are approximate)"
		}
		fmt.Fprintf(w, "  bus %s%s (trip %s)%s\n      %s  board at  %s\n      %s  get off at %s\n",
			l.Trip.Route, head, l.Trip.ID, note, clock(l.Dep), n.name(l.From), clock(l.Arr), n.name(l.To))
		ridden, free = true, l.Arr
	}
}

// answer prints one query. It returns 0 for a journey, 2 if none exists, 1 on bad input.
func (n *Network) answer(w io.Writer, from, to, at, date string, days int) int {
	fail := func(err error) int {
		fmt.Fprintln(w, "ERROR:", err)
		return 1
	}
	o, err := n.FindStops(from)
	if err != nil {
		return fail(err)
	}
	t, err := n.FindStops(to)
	if err != nil {
		return fail(err)
	}
	depart, err := parseTime(at)
	if err != nil || depart >= 2*day {
		return fail(fmt.Errorf("bad departure time %q, use HH:MM", at))
	}
	d := time.Now()
	if date != "" {
		if d, err = time.Parse("2006-01-02", date); err != nil {
			return fail(fmt.Errorf("bad date %q, use YYYY-MM-DD", date))
		}
	}
	d = time.Date(d.Year(), d.Month(), d.Day(), 0, 0, 0, 0, time.UTC)
	if j := n.Plan(o, t, d, depart, days); j != nil {
		n.describe(w, j, depart)
		return 0
	}
	fmt.Fprintf(w, "NO JOURNEY POSSIBLE from %q to %q leaving %s on %s (searched %d day(s) of timetables).\n",
		from, to, clock(depart), d.Format("Mon 2006-01-02"), days)
	served := func(stops []int32, pickup bool) bool {
		for _, s := range stops {
			near := []int32{s}
			for _, wk := range n.walks[s] {
				near = append(near, wk.To)
			}
			for _, x := range near {
				for _, pp := range n.at[x] {
					p := n.Patterns[pp.pat]
					c := p.Calls[pp.pos]
					if pickup && !c.NoPick && int(pp.pos) < len(p.Calls)-1 || !pickup && !c.NoDrop && pp.pos > 0 {
						return true
					}
				}
			}
		}
		return false
	}
	switch {
	case !served(o, true):
		fmt.Fprintln(w, "Reason: no bus in the timetable ever picks up at or near the start stop.")
	case !served(t, false):
		fmt.Fprintln(w, "Reason: no bus in the timetable ever sets down at or near the destination.")
	case n.hasCalendar && !n.anyService(d, days):
		fmt.Fprintln(w, "Reason: no services run on these dates (is the date inside the timetable period?).")
	default:
		fmt.Fprintln(w, "Reason: no sequence of buses connects them after that time.")
	}
	return 2
}

func (n *Network) anyService(d time.Time, days int) bool {
	for i := 0; i < days; i++ {
		for _, s := range n.services {
			if s.runs(d.AddDate(0, 0, i)) {
				return true
			}
		}
	}
	return false
}

func main() {
	feed := flag.String("gtfs", "", "GTFS directory or .zip (required)")
	from := flag.String("from", "", "start stop id or name")
	to := flag.String("to", "", "destination stop id or name")
	at := flag.String("at", "", "departure time HH:MM")
	date := flag.String("date", "", "travel date YYYY-MM-DD (default today)")
	change := flag.Float64("change", 3, "minimum minutes needed to change buses")
	days := flag.Int("days", 2, "days of timetable to search, counting the travel date")
	flag.Parse()
	if *feed == "" || *change < 0 || *change > 1440 || *days < 1 || *days > 31 || flag.NArg() > 0 {
		fmt.Fprintln(os.Stderr, "usage: journey -gtfs FEED [-from A -to B -at HH:MM] [-date YYYY-MM-DD] [-change MIN] [-days N]")
		fmt.Fprintln(os.Stderr, "without -from/-to/-at, reads lines \"from,to,HH:MM[,YYYY-MM-DD]\" from standard input")
		flag.PrintDefaults()
		os.Exit(1)
	}
	started := time.Now()
	n, err := Load(*feed, int32(*change*60))
	if err != nil {
		fmt.Fprintln(os.Stderr, "ERROR:", err)
		os.Exit(1)
	}
	for _, w := range n.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}
	fmt.Fprintf(os.Stderr, "loaded %d stops, %d trips in %v\n", len(n.Stops), n.Trips, time.Since(started).Round(time.Millisecond))

	if *from != "" || *to != "" || *at != "" {
		os.Exit(n.answer(os.Stdout, *from, *to, *at, *date, *days))
	}
	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		if strings.TrimSpace(in.Text()) == "" {
			continue
		}
		r := csv.NewReader(strings.NewReader(in.Text()))
		r.TrimLeadingSpace = true
		f, err := r.Read()
		if err != nil || len(f) < 3 || len(f) > 4 {
			fmt.Println("ERROR: expected from,to,HH:MM[,YYYY-MM-DD]")
			continue
		}
		d := *date
		if len(f) == 4 {
			d = f[3]
		}
		q := time.Now()
		n.answer(os.Stdout, f[0], f[1], f[2], d, *days)
		fmt.Fprintf(os.Stderr, "answered in %v\n", time.Since(q).Round(time.Microsecond))
		fmt.Println()
	}
	if err := in.Err(); err != nil {
		fmt.Fprintln(os.Stderr, "ERROR:", err)
		os.Exit(1)
	}
}
