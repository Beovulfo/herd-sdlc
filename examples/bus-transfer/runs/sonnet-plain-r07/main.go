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

// Find resolves a stop id, station id or name to the stops it stands for.
func (n *Network) Find(q string) ([]int32, error) {
	withKids := func(ids []int32) []int32 {
		for _, i := range slices.Clone(ids) {
			for k, s := range n.Stops {
				if s.Parent == n.Stops[i].ID && !slices.Contains(ids, int32(k)) {
					ids = append(ids, int32(k))
				}
			}
		}
		return ids
	}
	if i, ok := n.stopIdx[q]; ok {
		return withKids([]int32{i}), nil
	}
	var exact, partial []int32
	for i, s := range n.Stops {
		if strings.EqualFold(s.Name, q) {
			exact = append(exact, int32(i))
		} else if strings.Contains(strings.ToLower(s.Name), strings.ToLower(q)) {
			partial = append(partial, int32(i))
		}
	}
	list := func(ids []int32) string {
		var b strings.Builder
		for k, i := range ids {
			if k == 10 {
				fmt.Fprintf(&b, "\n  ... and %d more", len(ids)-k)
				break
			}
			fmt.Fprintf(&b, "\n  %s  %s", n.Stops[i].ID, n.Stops[i].Name)
		}
		return b.String()
	}
	if len(exact) > 0 {
		// Same-named stops are one place only if close together or in one station.
		a := n.Stops[exact[0]]
		for _, i := range exact[1:] {
			b := n.Stops[i]
			sameStation := a.Parent != "" && (b.Parent == a.Parent) || b.Parent == a.ID
			if !sameStation && !(a.HasPos && b.HasPos && metres(a, b) <= 300) {
				return nil, fmt.Errorf("several different stops are called %q; use a stop id:%s", q, list(exact))
			}
		}
		return withKids(exact), nil
	}
	if len(partial) > 0 {
		return nil, fmt.Errorf("no stop is called exactly %q; did you mean one of these?%s", q, list(partial))
	}
	return nil, fmt.Errorf("unknown stop %q", q)
}

func (n *Network) parseWhen(date, clock string) (int64, error) {
	if date == "" {
		date = time.Now().In(n.loc).Format("2006-01-02")
	}
	for _, layout := range []string{"2006-01-02 15:04", "2006-01-02 15:04:05"} {
		if t, err := time.ParseInLocation(layout, date+" "+clock, n.loc); err == nil {
			return t.Unix(), nil
		}
	}
	return 0, fmt.Errorf("bad date or time %q %q (want YYYY-MM-DD and HH:MM)", date, clock)
}

var errNoJourney = errors.New("no journey")

// Plan answers one query, writing the journey or the reason there is none.
func (n *Network) Plan(w io.Writer, fromQ, toQ, date, clock string, horizon int) error {
	from, err := n.Find(fromQ)
	if err != nil {
		return err
	}
	to, err := n.Find(toQ)
	if err != nil {
		return err
	}
	depart, err := n.parseWhen(date, clock)
	if err != nil {
		return err
	}
	j := n.Search(from, to, depart, horizon)
	if j == nil {
		fmt.Fprintf(w, "NO JOURNEY POSSIBLE from %s to %s.\nReason: %s\n", fromQ, toQ, n.why(from, to, depart, horizon))
		return errNoJourney
	}
	if len(j.Legs) == 0 {
		fmt.Fprintln(w, "You are already at your destination.")
		return nil
	}
	day := func(t int64) string { return time.Unix(t, 0).In(n.loc).Format("2006-01-02") }
	clk := func(t int64) string {
		x := time.Unix(t, 0).In(n.loc)
		s := x.Format("15:04")
		if x.Second() != 0 {
			s = x.Format("15:04:05")
		}
		if day(t) != day(depart) {
			s += x.Format(" (Mon 2 Jan)")
		}
		return s
	}
	buses := 0
	for _, l := range j.Legs {
		if !l.Walk {
			buses++
		}
	}
	name := func(s int32) string { return fmt.Sprintf("%s [%s]", n.Stops[s].Name, n.Stops[s].ID) }
	fmt.Fprintf(w, "Arrive %s. Leaving from %s on %s; %d bus(es), %d change(s).\n",
		clk(j.Arrive), clk(j.Legs[0].Depart), day(j.Legs[0].Depart), buses, max(0, buses-1))
	var prev *Leg
	for i := range j.Legs {
		l := &j.Legs[i]
		if l.Walk {
			fmt.Fprintf(w, "  Walk  %s -> %s (%d min)\n", name(l.From), name(l.To), (l.Arrive-l.Depart+59)/60)
			continue
		}
		if prev != nil {
			fmt.Fprintf(w, "  Change at %s (%d min between buses)\n", name(prev.To), (l.Depart-prev.Arrive)/60)
		}
		fmt.Fprintf(w, "  Bus %s  %s %s -> %s %s  (%d stop(s), trip %s)\n",
			l.Route, clk(l.Depart), name(l.From), clk(l.Arrive), name(l.To), l.Stops, l.TripID)
		prev = l
	}
	return nil
}

// why explains a failed search.
func (n *Network) why(from, to []int32, depart int64, horizon int) string {
	served := func(ids []int32) bool {
		for _, s := range ids {
			if len(n.visits[s]) > 0 {
				return true
			}
			for _, c := range n.changes[s] {
				if len(n.visits[c.to]) > 0 {
					return true
				}
			}
		}
		return false
	}
	switch {
	case !served(from):
		return "no bus serves the start stop."
	case !served(to):
		return "no bus serves the destination."
	case !n.Connected(from, to):
		return "no combination of routes links these stops, at any time. (If they are joined only on foot, try -walk 200.)"
	}
	running := false
	for _, d := range n.days(depart, horizon) {
		for i := range n.services {
			running = running || n.services[i].runs(d.num)
		}
	}
	if !running {
		return "the timetable has no service at all around that date; check the date, or the feed may be out of date."
	}
	return fmt.Sprintf("the routes connect, but no sequence of buses departing at or after that time arrives within %d day(s).", horizon)
}

func main() {
	data := flag.String("data", "", "GTFS folder or .zip (required)")
	from := flag.String("from", "", "start stop id or name")
	to := flag.String("to", "", "destination stop id or name")
	date := flag.String("date", "", "YYYY-MM-DD (default today)")
	clock := flag.String("time", "", "earliest departure HH:MM")
	change := flag.Float64("min-change", 3, "minimum minutes to change buses")
	walk := flag.Float64("walk", 0, "also allow walking between stops up to this many metres")
	horizon := flag.Int("days", 2, "give up if you cannot arrive within this many days")
	flag.Parse()
	if *data == "" || *change < 0 || *horizon < 1 || (*from == "") != (*to == "") || (*from != "" && *clock == "") {
		fmt.Fprintln(os.Stderr, "usage: journey -data FEED [-from STOP -to STOP -time HH:MM [-date YYYY-MM-DD]]\nWithout -from/-to, reads one query per line: FROM;TO;YYYY-MM-DD;HH:MM")
		flag.PrintDefaults()
		os.Exit(2)
	}
	start := time.Now()
	n, err := Load(*data, Options{MinChange: int(*change * 60), WalkRadius: *walk})
	if err != nil {
		fmt.Fprintln(os.Stderr, "cannot load timetable:", err)
		os.Exit(2)
	}
	for _, w := range n.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}
	fmt.Fprintf(os.Stderr, "loaded %d stops in %v\n", len(n.Stops), time.Since(start).Round(time.Millisecond))

	run := func(f, t, d, c string) int {
		start := time.Now()
		err := n.Plan(os.Stdout, f, t, d, c, *horizon)
		switch {
		case errors.Is(err, errNoJourney):
			return 1
		case err != nil:
			fmt.Println("error:", err)
			return 2
		}
		fmt.Fprintf(os.Stderr, "answered in %v\n", time.Since(start).Round(time.Microsecond))
		return 0
	}
	if *from != "" {
		os.Exit(run(*from, *to, *date, *clock))
	}
	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		p := strings.Split(in.Text(), ";")
		if len(p) != 4 {
			fmt.Println("error: want FROM;TO;YYYY-MM-DD;HH:MM")
			continue
		}
		run(strings.TrimSpace(p[0]), strings.TrimSpace(p[1]), strings.TrimSpace(p[2]), strings.TrimSpace(p[3]))
		fmt.Println()
	}
}
