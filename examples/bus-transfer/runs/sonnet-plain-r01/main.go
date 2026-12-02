// Command busplanner finds the earliest-arriving bus journey in a GTFS feed.
package main

import (
	"archive/zip"
	"bufio"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"os"
	"slices"
	"strings"
	"time"
)

// Find resolves a stop id, or else a stop name (any case), to a place.
func (n *Network) Find(query string) (int32, error) {
	for _, s := range n.Stops {
		if s.ID == query {
			return s.Place, nil
		}
	}
	var exact, partial []int
	q := strings.ToLower(query)
	for i, s := range n.Stops {
		if name := strings.ToLower(s.Name); name == q {
			exact = append(exact, i)
		} else if q != "" && strings.Contains(name, q) {
			partial = append(partial, i)
		}
	}
	if len(exact) > 0 {
		p := n.Stops[exact[0]].Place
		if !slices.ContainsFunc(exact, func(i int) bool { return n.Stops[i].Place != p }) {
			return p, nil
		}
	}
	matches, what := exact, "several stops are called"
	if len(exact) == 0 {
		matches, what = partial, "no stop is called exactly"
	}
	if len(matches) == 0 {
		return 0, fmt.Errorf("unknown stop %q", query)
	}
	msg := fmt.Sprintf("%s %q; use one of these ids:", what, query)
	for _, i := range matches[:min(len(matches), 10)] {
		msg += fmt.Sprintf("\n  %s  %s", n.Stops[i].ID, n.Stops[i].Name)
	}
	if len(matches) > 10 {
		msg += fmt.Sprintf("\n  ... and %d more", len(matches)-10)
	}
	return 0, errors.New(msg)
}

func clock(t int32, est bool) string {
	d := t / day
	t %= day
	s := fmt.Sprintf("%02d:%02d", t/3600, t/60%60)
	if t%60 != 0 {
		s += fmt.Sprintf(":%02d", t%60)
	}
	if est {
		s = "~" + s
	}
	if d > 0 {
		s += fmt.Sprintf(" (+%d day)", d)
	}
	return s
}

func (n *Network) stopLabel(i int32) string {
	s := n.Stops[i]
	if s.Name == "" {
		return s.ID
	}
	return fmt.Sprintf("%s [%s]", s.Name, s.ID)
}

// Plan answers one query on w and reports whether a journey exists.
func (n *Network) Plan(w io.Writer, fromQ, toQ, timeQ string, date time.Time, change int32) (bool, error) {
	from, err := n.Find(fromQ)
	if err != nil {
		return false, err
	}
	to, err := n.Find(toQ)
	if err != nil {
		return false, err
	}
	at, err := parseTime(timeQ)
	if err != nil || at < 0 || at >= day {
		return false, fmt.Errorf("departure time must be HH:MM between 00:00 and 23:59, got %q", timeQ)
	}
	head := fmt.Sprintf("%s -> %s, %s, leaving at or after %s", n.stopLabel(from), n.stopLabel(to), date.Format("Mon 2006-01-02"), clock(at, false))

	legs, ok := n.Search(from, to, date, at, change)
	if !ok {
		why := "buses do link these stops, but no connection works from that time until the end of the next day's service."
		if !n.Linked(from, to) {
			why = "no bus or combination of buses ever goes from the start to the destination, at any time."
		}
		if !slices.ContainsFunc(n.Trips, func(t Trip) bool {
			return n.Active(t.Service, date) || n.Active(t.Service, date.AddDate(0, 0, 1))
		}) {
			why = "the timetable has no buses at all on that date or the next; check that the feed covers it."
		}
		fmt.Fprintf(w, "%s\nNO JOURNEY POSSIBLE: %s\n", head, why)
		return false, nil
	}
	fmt.Fprintln(w, head)
	if len(legs) == 0 {
		fmt.Fprintln(w, "You are already at your destination.")
		return true, nil
	}
	approx := false
	for i, l := range legs {
		t := n.Trips[l.Trip]
		if i > 0 {
			wait := (l.Dep - legs[i-1].Arr) / 60
			where := n.stopLabel(legs[i-1].To)
			if l.From != legs[i-1].To {
				where += " to " + n.stopLabel(l.From)
			}
			fmt.Fprintf(w, "  change at %s (%d min)\n", where, wait)
		}
		bus := "bus " + t.Route
		if t.Headsign != "" {
			bus += " towards " + t.Headsign
		}
		fmt.Fprintf(w, "  %s  board %s at %s\n", clock(l.Dep, l.DepEst || t.Approx), bus, n.stopLabel(l.From))
		fmt.Fprintf(w, "  %s  get off at %s\n", clock(l.Arr, l.ArrEst || t.Approx), n.stopLabel(l.To))
		approx = approx || l.DepEst || l.ArrEst || t.Approx
	}
	last := legs[len(legs)-1]
	fmt.Fprintf(w, "Arrive %s after %d change(s), %d min after your requested time.\n",
		clock(last.Arr, last.ArrEst || n.Trips[last.Trip].Approx), len(legs)-1, (last.Arr-at+59)/60)
	if approx {
		fmt.Fprintln(w, "~ marks an estimated time; connections that depend on it are not guaranteed.")
	}
	return true, nil
}

func open(path string) (fs.FS, error) {
	if strings.HasSuffix(strings.ToLower(path), ".zip") {
		return zip.OpenReader(path)
	}
	return os.DirFS(path), nil
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "error:", err)
	os.Exit(2)
}

func main() {
	data := flag.String("data", "", "GTFS feed: directory or .zip")
	from := flag.String("from", "", "start stop (id or name)")
	to := flag.String("to", "", "destination stop (id or name)")
	at := flag.String("time", "", "earliest departure, HH:MM")
	dateQ := flag.String("date", "", "travel date, YYYY-MM-DD (default today)")
	change := flag.Int("change", 3, "minimum minutes to change buses (at least 1)")
	flag.Parse()
	if *data == "" || flag.NArg() > 0 || (*from == "") != (*to == "") || (*from == "") != (*at == "") {
		fmt.Fprintln(os.Stderr, "usage: busplanner -data FEED [-from STOP -to STOP -time HH:MM] [-date YYYY-MM-DD] [-change MIN]")
		fmt.Fprintln(os.Stderr, "Without -from/-to/-time, reads queries 'from;to;HH:MM' from standard input.")
		flag.PrintDefaults()
		os.Exit(2)
	}
	if *change < 1 || *change > 1440 {
		fail(errors.New("-change must be between 1 and 1440 minutes"))
	}
	date := time.Now()
	if *dateQ != "" {
		var err error
		if date, err = time.Parse("2006-01-02", *dateQ); err != nil {
			fail(fmt.Errorf("bad -date %q, want YYYY-MM-DD", *dateQ))
		}
	}
	// Calendar arithmetic in UTC, free of daylight-saving jumps.
	date = time.Date(date.Year(), date.Month(), date.Day(), 0, 0, 0, 0, time.UTC)

	feed, err := open(*data)
	if err != nil {
		fail(err)
	}
	n, err := Load(feed)
	if err != nil {
		fail(err)
	}
	for _, w := range n.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}

	if *from != "" {
		ok, err := n.Plan(os.Stdout, *from, *to, *at, date, int32(*change*60))
		if err != nil {
			fail(err)
		}
		if !ok {
			os.Exit(1)
		}
		return
	}
	fmt.Fprintln(os.Stderr, "ready: enter 'from;to;HH:MM' (Ctrl-D to quit)")
	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		p := strings.Split(in.Text(), ";")
		if len(p) != 3 {
			fmt.Println("error: expected 'from;to;HH:MM'")
		} else if _, err := n.Plan(os.Stdout, strings.TrimSpace(p[0]), strings.TrimSpace(p[1]), strings.TrimSpace(p[2]), date, int32(*change*60)); err != nil {
			fmt.Println("error:", err)
		}
		fmt.Println()
	}
	if err := in.Err(); err != nil {
		fail(err)
	}
}
