// Command planner finds the earliest-arriving bus journey in a GTFS timetable.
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

func main() {
	os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr))
}

// Exit codes: 0 journey found, 1 no journey, 2 bad input.
func run(args []string, in io.Reader, out, errOut io.Writer) int {
	fl := flag.NewFlagSet("planner", flag.ContinueOnError)
	fl.SetOutput(errOut)
	data := fl.String("data", "", "GTFS directory or zip file (required)")
	from := fl.String("from", "", "start stop: id or name")
	to := fl.String("to", "", "destination stop: id or name")
	date := fl.String("date", "", "travel date YYYY-MM-DD (default today)")
	at := fl.String("time", "", "departure time HH:MM (default now)")
	change := fl.Duration("min-change", 3*time.Minute, "shortest time to change buses")
	horizon := fl.Duration("horizon", 24*time.Hour, "latest arrival, counted from departure")
	radius := fl.Float64("walk-radius", 0, "also allow changes between stops this many metres apart (straight line)")
	speed := fl.Float64("walk-speed", 1.0, "walking speed in metres per second")
	if err := fl.Parse(args); err != nil {
		return 2
	}
	fail := func(err error) int {
		fmt.Fprintln(errOut, "error:", err)
		return 2
	}
	if *data == "" || (*from == "") != (*to == "") || fl.NArg() > 0 {
		fl.Usage()
		return 2
	}
	if *horizon <= 0 || *horizon > 14*24*time.Hour {
		return fail(errors.New("-horizon must be between 0 and 336h"))
	}
	n, err := Load(*data, Options{MinChange: *change, WalkRadius: *radius, WalkSpeed: *speed})
	if err != nil {
		return fail(err)
	}
	for _, w := range n.Warnings {
		fmt.Fprintln(errOut, "warning:", w)
	}
	names := newIndex(n)

	query := func(from, to, date, at string) int {
		now := time.Now()
		if date == "" {
			date = now.Format("2006-01-02")
		}
		if at == "" {
			at = now.Format("15:04")
		}
		day, err := time.Parse("2006-01-02", date)
		if err != nil {
			return fail(fmt.Errorf("bad date %q, want YYYY-MM-DD", date))
		}
		depart, err := parseTime(at)
		if err != nil || depart >= daySeconds {
			return fail(fmt.Errorf("bad time %q, want HH:MM", at))
		}
		origins, err := names.find(from)
		if err != nil {
			return fail(err)
		}
		targets, err := names.find(to)
		if err != nil {
			return fail(err)
		}
		j, why := n.Plan(origins, targets, day, int(depart), *horizon)
		if why != Found {
			fmt.Fprintf(out, "NO JOURNEY from %s to %s leaving %s at %s.\n", n.label(origins[0]), n.label(targets[0]), date, clock(int(depart)))
			switch why {
			case NotLinked:
				fmt.Fprintln(out, "No combination of buses in the timetable links these stops, on any day or at any time.")
			case NoService:
				fmt.Fprintf(out, "No bus runs in the %g hours after that time. %s\n", horizon.Hours(), n.coverage())
			default:
				fmt.Fprintf(out, "The stops are linked, but no journey from that time arrives within %g hours.\n", horizon.Hours())
			}
			if why != NoService && *radius == 0 {
				fmt.Fprintln(out, "Changes on foot were only considered where the data defines them; -walk-radius 150 also allows nearby stops.")
			}
			return 1
		}
		n.print(out, j, date, int(depart))
		return 0
	}

	if *from != "" {
		return query(*from, *to, *date, *at)
	}
	// Interactive: load once, answer many queries.
	fmt.Fprintf(errOut, "%d stops, %d trips loaded. Enter: from;to[;YYYY-MM-DD[;HH:MM]]\n", len(n.Stops), len(n.Trips))
	sc := bufio.NewScanner(in)
	for sc.Scan() {
		if strings.TrimSpace(sc.Text()) == "" {
			continue
		}
		f := strings.Split(sc.Text(), ";")
		for i := range f {
			f[i] = strings.TrimSpace(f[i])
		}
		if len(f) < 2 || len(f) > 4 {
			fmt.Fprintln(errOut, "error: enter from;to[;date[;time]]")
			continue
		}
		if len(f) < 3 {
			f = append(f, *date)
		}
		if len(f) < 4 {
			f = append(f, *at)
		}
		query(f[0], f[1], f[2], f[3])
		fmt.Fprintln(out)
	}
	if err := sc.Err(); err != nil {
		return fail(err)
	}
	return 0
}

type index struct {
	n        *Network
	id       map[string]int32
	name     map[string][]int32
	children map[string][]int32
}

func newIndex(n *Network) *index {
	x := &index{n, map[string]int32{}, map[string][]int32{}, map[string][]int32{}}
	for i, s := range n.Stops {
		x.id[s.ID] = int32(i)
		key := strings.ToLower(s.Name)
		x.name[key] = append(x.name[key], int32(i))
		if s.Parent != "" {
			x.children[s.Parent] = append(x.children[s.Parent], int32(i))
		}
	}
	return x
}

// find turns what the user typed into the stops it stands for. A station stands
// for its platforms; a name shared by stops close together stands for them all.
func (x *index) find(q string) ([]int32, error) {
	var found []int32
	if i, ok := x.id[q]; ok {
		found = []int32{i}
	} else {
		found = x.name[strings.ToLower(q)]
	}
	if len(found) == 0 {
		var like []string
		for _, s := range x.n.Stops {
			if q != "" && strings.Contains(strings.ToLower(s.Name), strings.ToLower(q)) {
				like = append(like, fmt.Sprintf("%s [%s]", s.Name, s.ID))
				if len(like) == 8 {
					break
				}
			}
		}
		if like != nil {
			return nil, fmt.Errorf("no stop called %q. Did you mean: %s", q, strings.Join(like, ", "))
		}
		return nil, fmt.Errorf("no stop called %q", q)
	}
	var all []int32
	for _, i := range found {
		all = append(all, i)
		all = append(all, x.children[x.n.Stops[i].ID]...)
	}
	slices.Sort(all)
	all = slices.Compact(all)
	if len(found) > 1 && !x.samePlace(found) {
		var ids []string
		for _, i := range found {
			ids = append(ids, x.n.Stops[i].ID)
		}
		return nil, fmt.Errorf("several different stops are called %q; use one of these ids: %s", q, strings.Join(ids, ", "))
	}
	return all, nil
}

func (x *index) samePlace(stops []int32) bool {
	first := x.n.Stops[stops[0]]
	station := func(s Stop) string {
		if s.Parent != "" {
			return s.Parent
		}
		return s.ID
	}
	for _, i := range stops[1:] {
		s := x.n.Stops[i]
		if station(s) != station(first) && !(s.HasPos && first.HasPos && metresBetween(s, first) <= 250) {
			return false
		}
	}
	return true
}

func (n *Network) label(i int32) string {
	s := n.Stops[i]
	if s.Name == "" {
		return "[" + s.ID + "]"
	}
	return fmt.Sprintf("%s [%s]", s.Name, s.ID)
}

func (n *Network) coverage() string {
	lo, hi := 0, 0
	add := func(d int) {
		if d == 0 {
			return
		}
		if lo == 0 || d < lo {
			lo = d
		}
		hi = max(hi, d)
	}
	for _, s := range n.Services {
		add(s.Start)
		add(s.End)
		for d := range s.Added {
			add(d)
		}
	}
	iso := func(d int) string { return fmt.Sprintf("%04d-%02d-%02d", d/10000, d/100%100, d%100) }
	return fmt.Sprintf("(The timetable covers %s to %s.)", iso(lo), iso(hi))
}

// clock formats seconds after midnight, marking later days with +N.
func clock(s int) string {
	days := s / daySeconds
	s %= daySeconds
	out := fmt.Sprintf("%02d:%02d", s/3600, s/60%60)
	if s%60 != 0 {
		out += fmt.Sprintf(":%02d", s%60)
	}
	if days > 0 {
		out += fmt.Sprintf(" (+%dd)", days)
	}
	return out
}

func (n *Network) print(w io.Writer, j *Journey, date string, depart int) {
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
	fmt.Fprintf(w, "%s: arrive %s (%d min after %s), %d bus(es)\n", date, clock(j.Arrive), (j.Arrive-depart+59)/60, clock(depart), buses)
	rode := false
	for i, l := range j.Legs {
		if l.Trip == nil {
			fmt.Fprintf(w, "  Walk from %s to %s (%d min allowed)\n", n.label(l.From), n.label(l.To), (l.Arr-l.Dep+59)/60)
			continue
		}
		if rode {
			prev := i - 1
			if j.Legs[prev].Trip == nil {
				prev--
			}
			fmt.Fprintf(w, "  Change at %s (%d min between buses)\n", n.label(l.From), (l.Dep-j.Legs[prev].Arr)/60)
		}
		rode = true
		toward := ""
		if l.Trip.Headsign != "" {
			toward = " towards " + l.Trip.Headsign
		}
		fmt.Fprintf(w, "  Bus %s%s\n    %s  board at %s\n    %s  get off at %s (%d stop(s))\n",
			l.Trip.Route, toward, clock(l.Dep), n.label(l.From), clock(l.Arr), n.label(l.To), l.Stops)
	}
}
