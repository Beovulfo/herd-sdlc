// Command busplan finds the earliest-arriving bus journey in a GTFS feed.
package main

import (
	"bufio"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"slices"
	"strings"
	"time"
)

const usage = `usage:
  busplan -feed FEED -from STOP -to STOP -time HH:MM [-date YYYY-MM-DD]
  busplan -feed FEED -interactive     (load once, then answer many questions)

FEED is a GTFS folder or .zip. STOP is a stop id or a stop name.
Exit status: 0 journey found, 2 no journey possible, 1 error.
`

// FindStops turns a stop id or name into the stops it stands for.
func (n *Network) FindStops(query string) ([]int32, error) {
	var hits []int32
	if i, ok := n.stopIdx[query]; ok {
		hits = []int32{i}
	} else {
		for i, s := range n.Stops {
			if strings.EqualFold(s.Name, query) && (s.boardable || s.station) {
				hits = append(hits, int32(i))
			}
		}
		// One name used for places far apart: make the user choose.
		for _, h := range hits {
			a, b := n.Stops[hits[0]], n.Stops[h]
			sameStation := h == hits[0] || (a.parent >= 0 && a.parent == b.parent) ||
				a.parent == h || b.parent == hits[0]
			if !sameStation && !(metres(a, b) <= 500) {
				return nil, fmt.Errorf("several different stops are called %q; use an id:%s", query, n.list(hits))
			}
		}
	}
	if len(hits) == 0 {
		var near []int32
		low := strings.ToLower(query)
		for i, s := range n.Stops {
			if low != "" && strings.Contains(strings.ToLower(s.Name), low) {
				near = append(near, int32(i))
			}
		}
		if len(near) > 0 {
			return nil, fmt.Errorf("unknown stop %q. Did you mean:%s", query, n.list(near))
		}
		return nil, fmt.Errorf("unknown stop %q", query)
	}
	// A station means any of its platforms.
	out := slices.Clone(hits)
	for i, s := range n.Stops {
		if s.parent >= 0 && s.boardable && slices.Contains(hits, s.parent) && !slices.Contains(out, int32(i)) {
			out = append(out, int32(i))
		}
	}
	return out, nil
}

func (n *Network) list(stops []int32) string {
	var b strings.Builder
	for i, s := range stops {
		if i == 10 {
			fmt.Fprintf(&b, "\n  ... and %d more", len(stops)-i)
			break
		}
		fmt.Fprintf(&b, "\n  %s  %s", n.Stops[s].ID, n.Stops[s].Name)
	}
	return b.String()
}

// Print writes a journey for a passenger.
func (n *Network) Print(w io.Writer, j *Journey, asked time.Time) {
	y, m, d := asked.Date()
	clock := func(t time.Time) string {
		s := t.Format("15:04")
		if t.Second() != 0 {
			s = t.Format("15:04:05")
		}
		if a, b, c := t.Date(); a != y || b != m || c != d {
			s += " (" + t.Format("Mon 2 Jan") + ")"
		}
		return s
	}
	name := func(s int32) string { return fmt.Sprintf("%s [%s]", n.Stops[s].Name, n.Stops[s].ID) }
	mins := func(d time.Duration) int { return int(d.Minutes()) }
	changes := max(j.Buses()-1, 0)
	fmt.Fprintf(w, "Leave %s, arrive %s (%d min). Buses: %d, changes: %d.\n",
		clock(j.Depart), clock(j.Arrive), mins(j.Arrive.Sub(j.Depart)), j.Buses(), changes)
	var prev *Leg // previous bus
	for i := range j.Legs {
		l := &j.Legs[i]
		if l.Walk {
			fmt.Fprintf(w, "  Walk from %s to %s (%d min)\n", name(l.From), name(l.To), mins(l.Arrive.Sub(l.Depart)+59*time.Second))
			continue
		}
		if prev != nil {
			fmt.Fprintf(w, "  Change at %s: %d min between buses\n", name(l.From), mins(l.Depart.Sub(prev.Arrive)))
		}
		head := ""
		if l.Headsign != "" {
			head = " towards " + l.Headsign
		}
		fmt.Fprintf(w, "  Bus %s%s\n    board  %s at %s\n    get off %s at %s\n",
			l.Route, head, clock(l.Depart), name(l.From), clock(l.Arrive), name(l.To))
		prev = l
	}
	if n.approximate {
		fmt.Fprintln(w, "Note: some routes run \"every N minutes\", so their times are approximate.")
	}
}

type app struct {
	n         *Network
	daysAhead int
}

func (a *app) answer(from, to, clock, date string) error {
	if from == "" || to == "" || clock == "" {
		return errors.New("start, destination and departure time are all required")
	}
	if date == "" {
		if a.n.hasCalendar {
			return errors.New("this timetable differs from day to day: give the date (YYYY-MM-DD)")
		}
		date = time.Now().In(a.n.loc).Format("2006-01-02")
	}
	day, err := time.Parse("2006-01-02", date)
	if err != nil {
		return fmt.Errorf("bad date %q, expected YYYY-MM-DD", date)
	}
	secs, err := parseTime(clock)
	if err != nil || secs >= 86400 {
		return fmt.Errorf("bad time %q, expected HH:MM between 00:00 and 23:59", clock)
	}
	at := day.Add(time.Duration(secs) * time.Second)
	src, err := a.n.FindStops(from)
	if err != nil {
		return err
	}
	dst, err := a.n.FindStops(to)
	if err != nil {
		return err
	}
	j, err := a.n.Plan(Query{From: src, To: dst, At: at, DaysAhead: a.daysAhead})
	if err != nil {
		return err
	}
	a.n.Print(os.Stdout, j, at)
	return nil
}

func main() {
	feed := flag.String("feed", "", "GTFS folder or zip")
	from := flag.String("from", "", "start stop (id or name)")
	to := flag.String("to", "", "destination stop (id or name)")
	clock := flag.String("time", "", "departure time HH:MM")
	date := flag.String("date", "", "departure date YYYY-MM-DD")
	change := flag.Int("min-change", 3, "minutes needed to change buses")
	walkR := flag.Float64("walk", 0, "also allow walking between stops up to this many metres apart (straight line)")
	ahead := flag.Int("days-ahead", 1, "how many days after the start date to keep looking")
	interactive := flag.Bool("interactive", false, "read questions from standard input")
	flag.Usage = func() {
		fmt.Fprint(os.Stderr, usage, "\noptions:\n")
		flag.PrintDefaults()
	}
	flag.Parse()
	if *feed == "" || flag.NArg() > 0 || *change < 0 {
		flag.Usage()
		os.Exit(1)
	}
	began := time.Now()
	n, err := Load(*feed, Options{MinChange: *change * 60, WalkRadius: *walkR})
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
	for _, w := range n.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}
	a := &app{n, *ahead}
	if !*interactive {
		if err := a.answer(*from, *to, *clock, *date); err != nil {
			var none *NoJourney
			if errors.As(err, &none) {
				fmt.Println(err)
				os.Exit(2)
			}
			fmt.Fprintln(os.Stderr, "error:", err)
			os.Exit(1)
		}
		return
	}
	fmt.Fprintf(os.Stderr, "Loaded %d stops, %d trips in %v.\nType: FROM ; TO ; HH:MM [; YYYY-MM-DD]   (Ctrl-D to quit)\n",
		len(n.Stops), n.TripCount, time.Since(began).Round(time.Millisecond))
	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		f := strings.Split(in.Text(), ";")
		for i := range f {
			f[i] = strings.TrimSpace(f[i])
		}
		if len(f) == 1 && f[0] == "" {
			continue
		}
		if len(f) == 3 {
			f = append(f, *date)
		}
		if len(f) != 4 {
			fmt.Println("error: expected FROM ; TO ; HH:MM [; YYYY-MM-DD]")
			continue
		}
		began := time.Now()
		if err := a.answer(f[0], f[1], f[2], f[3]); err != nil {
			var none *NoJourney
			if errors.As(err, &none) {
				fmt.Println(err)
			} else {
				fmt.Println("error:", err)
			}
		}
		fmt.Fprintf(os.Stderr, "(%v)\n\n", time.Since(began).Round(10*time.Microsecond))
	}
	if err := in.Err(); err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
}
