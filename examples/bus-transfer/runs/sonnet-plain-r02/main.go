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

// FindStops resolves a stop id or name to the stops it stands for.
func (n *Network) FindStops(q string) ([]int32, error) {
	var named, partial []int32
	byID := int32(-1)
	low := strings.ToLower(strings.TrimSpace(q))
	if low == "" {
		return nil, errors.New("no stop given")
	}
	for i, s := range n.Stops {
		if s.ID == q {
			byID = int32(i)
		}
		if name := strings.ToLower(s.Name); name == low {
			named = append(named, int32(i))
		} else if strings.Contains(name, low) {
			partial = append(partial, int32(i))
		}
	}
	var found []int32
	switch {
	case byID >= 0:
		found = []int32{byID}
	case len(named) > 0:
		// Same-named stops close together (both sides of a road) count as one place.
		for _, i := range named[1:] {
			a, b := n.Stops[named[0]], n.Stops[i]
			sameStation := a.Parent != "" && (a.Parent == b.Parent || a.Parent == b.ID) || b.Parent == a.ID
			if !sameStation && !(a.HasPos && b.HasPos && metres(a, b) <= 300) {
				return nil, n.ambiguous(q, named)
			}
		}
		found = named
	case len(partial) == 1:
		found = partial
	case len(partial) > 1:
		return nil, n.ambiguous(q, partial)
	default:
		return nil, fmt.Errorf("unknown stop %q", q)
	}
	// A station stands for all of its platforms.
	for i, s := range n.Stops {
		for _, f := range found {
			if s.Parent == n.Stops[f].ID && !slices.Contains(found, int32(i)) {
				found = append(found, int32(i))
			}
		}
	}
	return found, nil
}

func (n *Network) ambiguous(q string, c []int32) error {
	var b strings.Builder
	fmt.Fprintf(&b, "%q matches several stops; use a stop id:", q)
	for i, s := range c {
		if i == 10 {
			fmt.Fprintf(&b, "\n  ... and %d more", len(c)-i)
			break
		}
		fmt.Fprintf(&b, "\n  %s  %s", n.Stops[s].ID, n.Stops[s].Name)
	}
	return errors.New(b.String())
}

func clock(t int32) string {
	d := t / day
	t -= d * day
	s := fmt.Sprintf("%02d:%02d", t/3600, t/60%60)
	if t%60 != 0 {
		s += fmt.Sprintf(":%02d", t%60)
	}
	if d > 0 {
		s += fmt.Sprintf(" (+%dd)", d)
	}
	return s
}

func (n *Network) label(s int32) string {
	if n.Stops[s].Name == "" {
		return n.Stops[s].ID
	}
	return fmt.Sprintf("%s [%s]", n.Stops[s].Name, n.Stops[s].ID)
}

func (n *Network) Print(w io.Writer, j Journey) {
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
		clock(j.Arrive), (j.Arrive-j.Depart+59)/60, clock(j.Depart), buses, max(buses-1, 0))
	ridden := false
	for i, l := range j.Legs {
		if l.Trip == nil {
			fmt.Fprintf(w, "  Walk    %s -> %s (allow %d min)\n", n.label(l.From), n.label(l.To), (l.Arr-l.Dep+59)/60)
			continue
		}
		if ridden {
			prev := j.Legs[i-1]
			at := prev.To
			fmt.Fprintf(w, "  Change at %s (%d min until the next bus)\n", n.label(at), (l.Dep-prev.Arr)/60)
		}
		ridden = true
		head := ""
		if l.Trip.Headsign != "" {
			head = " towards " + l.Trip.Headsign
		}
		fmt.Fprintf(w, "  Bus %s%s (trip %s)\n", n.Routes[l.Trip.Route].Name, head, l.Trip.ID)
		fmt.Fprintf(w, "    %s  board  %s\n    %s  alight %s\n", clock(l.Dep), n.label(l.From), clock(l.Arr), n.label(l.To))
	}
}

// answer plans one query and prints the result. found is false if there is no journey.
func (n *Network) answer(w io.Writer, fromQ, toQ, at, dateQ string, daysAhead int) (found bool, err error) {
	origins, err := n.FindStops(fromQ)
	if err != nil {
		return false, err
	}
	dests, err := n.FindStops(toQ)
	if err != nil {
		return false, err
	}
	depart, err := parseTime(at)
	if err != nil || depart >= day {
		return false, fmt.Errorf("bad departure time %q (use HH:MM)", at)
	}
	date, err := time.Parse("2006-01-02", dateQ)
	if err != nil {
		return false, fmt.Errorf("bad date %q (use YYYY-MM-DD)", dateQ)
	}
	j, ok := n.Search(origins, dests, date, depart, daysAhead)
	if ok {
		n.Print(w, j)
		return true, nil
	}
	fmt.Fprintf(w, "NO JOURNEY POSSIBLE from %s to %s leaving %s at %s or later (timetables checked up to %s).\n",
		fromQ, toQ, dateQ, clock(depart), date.AddDate(0, 0, daysAhead).Format("2006-01-02"))
	for _, e := range []struct {
		stops []int32
		q     string
	}{{origins, fromQ}, {dests, toQ}} {
		if !slices.ContainsFunc(e.stops, func(s int32) bool { return len(n.visits[s]) > 0 || len(n.walks[s]) > 0 }) {
			fmt.Fprintf(w, "No bus ever calls at %s.\n", e.q)
		}
	}
	running := false
	for i := range n.Services {
		for d := 0; d <= daysAhead; d++ {
			running = running || n.Services[i].RunsOn(date.AddDate(0, 0, d))
		}
	}
	if !running {
		fmt.Fprintln(w, "No service runs at all on those dates: check that the timetable covers them.")
	}
	if !slices.ContainsFunc(n.walks, func(w []walk) bool { return len(w) > 0 }) {
		fmt.Fprintln(w, "Note: no walking between stops was allowed, so changes only happen at the same stop. Try -walk 200.")
	}
	return false, nil
}

// Exit codes: 0 journey found, 1 no journey, 2 error.
func main() {
	feed := flag.String("feed", "", "GTFS directory or .zip (required)")
	fromQ := flag.String("from", "", "start stop id or name")
	toQ := flag.String("to", "", "destination stop id or name")
	at := flag.String("at", "", "departure time HH:MM")
	date := flag.String("date", time.Now().Format("2006-01-02"), "departure date YYYY-MM-DD")
	change := flag.Float64("change", 3, "minimum minutes to change buses")
	radius := flag.Float64("walk", 0, "also allow walking between stops up to this many metres apart (straight line)")
	ahead := flag.Int("days-ahead", 1, "how many days after -date to look for buses")
	flag.Parse()
	fail := func(err error) {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(2)
	}
	interactive := *fromQ == "" && *toQ == "" && *at == ""
	if *feed == "" || !interactive && (*fromQ == "" || *toQ == "" || *at == "") {
		fail(errors.New("need -feed, and either all of -from -to -at, or none of them to read queries from standard input"))
	}
	if !(*change >= 0 && *change <= 1440) || !(*radius >= 0 && *radius <= 5000) || *ahead < 0 || *ahead > 30 {
		fail(errors.New("-change must be 0..1440, -walk 0..5000, -days-ahead 0..30"))
	}
	start := time.Now()
	n, err := Load(*feed, Options{Change: int32(*change * 60), WalkRadius: *radius, WalkSpeed: 1.1})
	if err != nil {
		fail(err)
	}
	for _, w := range n.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}
	fmt.Fprintf(os.Stderr, "loaded %d stops, %d routes in %v\n", len(n.Stops), len(n.Routes), time.Since(start).Round(time.Millisecond))

	if !interactive {
		found, err := n.answer(os.Stdout, *fromQ, *toQ, *at, *date, *ahead)
		if err != nil {
			fail(err)
		}
		if !found {
			os.Exit(1)
		}
		return
	}
	fmt.Fprintln(os.Stderr, "enter queries as: from | to | HH:MM [| YYYY-MM-DD]")
	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		p := strings.Split(in.Text(), "|")
		for i := range p {
			p[i] = strings.TrimSpace(p[i])
		}
		if len(p) == 3 {
			p = append(p, *date)
		}
		if len(p) != 4 {
			fmt.Println("error: expected: from | to | HH:MM [| YYYY-MM-DD]")
			continue
		}
		t := time.Now()
		if _, err := n.answer(os.Stdout, p[0], p[1], p[2], p[3], *ahead); err != nil {
			fmt.Println("error:", err)
		}
		fmt.Fprintf(os.Stderr, "(%v)\n", time.Since(t).Round(10*time.Microsecond))
		fmt.Println()
	}
}
