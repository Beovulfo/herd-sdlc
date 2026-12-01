// Command busplanner finds the earliest-arriving bus journey in a GTFS feed.
package main

import (
	"bufio"
	"errors"
	"flag"
	"fmt"
	"io"
	"math"
	"os"
	"strings"
	"time"
)

const (
	exitFound   = 0
	exitNoRoute = 1
	exitError   = 2
)

func main() {
	os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr))
}

func run(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	fl := flag.NewFlagSet("busplanner", flag.ContinueOnError)
	fl.SetOutput(stderr)
	feed := fl.String("feed", "", "GTFS folder or .zip file (required)")
	from := fl.String("from", "", "start stop: stop_id or name")
	to := fl.String("to", "", "destination: stop_id or name")
	at := fl.String("time", "", "earliest departure, HH:MM (default now)")
	day := fl.String("date", "", "travel date, YYYY-MM-DD (default today)")
	change := fl.Float64("change", 3, "minimum minutes needed to change buses")
	if err := fl.Parse(args); err != nil {
		return exitError
	}
	fail := func(err error) int {
		fmt.Fprintln(stderr, "error:", err)
		return exitError
	}
	if *feed == "" || (*from == "") != (*to == "") || fl.NArg() > 0 {
		fmt.Fprintln(stderr, "usage: busplanner -feed DIR|ZIP [-from STOP -to STOP] [-time HH:MM] [-date YYYY-MM-DD] [-change MIN]")
		fmt.Fprintln(stderr, "Without -from and -to, reads one query per line: FROM;TO[;HH:MM[;YYYY-MM-DD]]")
		fl.PrintDefaults()
		return exitError
	}
	if math.IsNaN(*change) || *change < 0 || *change > 24*60 {
		return fail(errors.New("-change must be between 0 and 1440 minutes"))
	}

	started := time.Now()
	n, err := Load(*feed, int32(math.Ceil(*change*60)))
	if err != nil {
		return fail(err)
	}
	for _, w := range n.Warnings {
		fmt.Fprintln(stderr, "warning:", w)
	}

	query := func(from, to, at, day string) int {
		origins, err := n.FindStops(from)
		if err != nil {
			return fail(err)
		}
		dests, err := n.FindStops(to)
		if err != nil {
			return fail(err)
		}
		now := time.Now()
		if at == "" {
			at = now.Format("15:04")
		}
		depart, err := parseTime(at)
		if err != nil || depart >= daySeconds {
			return fail(fmt.Errorf("bad time %q (want HH:MM, before 24:00)", at))
		}
		if day == "" {
			day = now.Format("2006-01-02")
		}
		date, err := time.Parse("2006-01-02", day)
		if err != nil {
			return fail(fmt.Errorf("bad date %q (want YYYY-MM-DD)", day))
		}
		j := n.Plan(origins, dests, date, depart)
		if j == nil {
			fmt.Fprintln(stdout, n.explainNone(origins, dests, date, depart))
			return exitNoRoute
		}
		n.print(stdout, j, dests, date, depart)
		return exitFound
	}

	if *from != "" {
		return query(*from, *to, *at, *day)
	}
	fmt.Fprintf(stderr, "Loaded %d stops in %.1fs. Enter FROM;TO[;HH:MM[;YYYY-MM-DD]]\n", len(n.Stops), time.Since(started).Seconds())
	sc := bufio.NewScanner(stdin)
	code := exitFound
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" {
			continue
		}
		f := strings.Split(line, ";")
		if len(f) < 2 || len(f) > 4 {
			code = max(code, fail(errors.New("want FROM;TO[;HH:MM[;YYYY-MM-DD]]")))
			continue
		}
		for i := range f {
			f[i] = strings.TrimSpace(f[i])
		}
		f = append(f, "", "")
		if f[2] == "" {
			f[2] = *at
		}
		if f[3] == "" {
			f[3] = *day
		}
		code = max(code, query(f[0], f[1], f[2], f[3]))
		fmt.Fprintln(stdout)
	}
	if err := sc.Err(); err != nil {
		return fail(err)
	}
	return code
}

// FindStops resolves what the user typed: a stop_id, or a stop or station
// name. A station stands for all its platforms. Stops sharing a name are taken
// together only if they are one station or close to each other.
func (n *Network) FindStops(q string) ([]int32, error) {
	var found []int32
	if i, ok := n.stopIndex[q]; ok {
		found = []int32{i}
	} else {
		for i, s := range n.Stops {
			if strings.EqualFold(s.Name, q) {
				found = append(found, int32(i))
			}
		}
		if len(found) > 1 && !n.samePlace(found) {
			return nil, fmt.Errorf("several different stops are called %q; use a stop_id:\n%s", q, n.list(found))
		}
	}
	if len(found) == 0 {
		var near []int32
		for i, s := range n.Stops {
			if q != "" && strings.Contains(strings.ToLower(s.Name), strings.ToLower(q)) {
				near = append(near, int32(i))
			}
		}
		if len(near) > 0 {
			return nil, fmt.Errorf("no stop called %q. Did you mean:\n%s", q, n.list(near))
		}
		return nil, fmt.Errorf("no stop with id or name %q", q)
	}
	// Add the platforms of any station found.
	stations := map[string]bool{}
	have := map[int32]bool{}
	for _, i := range found {
		stations[n.Stops[i].ID] = true
		have[i] = true
	}
	for i, s := range n.Stops {
		if stations[s.Parent] && !have[int32(i)] {
			found = append(found, int32(i))
		}
	}
	return found, nil
}

// samePlace reports whether same-named stops are within about 300 m of each
// other or belong to one station.
func (n *Network) samePlace(ids []int32) bool {
	station := func(i int32) string {
		if p := n.Stops[i].Parent; p != "" {
			return p
		}
		return n.Stops[i].ID
	}
	a := n.Stops[ids[0]]
	for _, i := range ids[1:] {
		if station(i) == station(ids[0]) {
			continue
		}
		b := n.Stops[i]
		if !a.HasPos || !b.HasPos {
			return false
		}
		dy := (a.Lat - b.Lat) * 111_000
		dx := (a.Lon - b.Lon) * 111_000 * math.Cos(a.Lat*math.Pi/180)
		if math.Hypot(dx, dy) > 300 {
			return false
		}
	}
	return true
}

func (n *Network) list(ids []int32) string {
	var b strings.Builder
	for k, i := range ids {
		if k == 10 {
			fmt.Fprintf(&b, "  ... and %d more", len(ids)-10)
			break
		}
		s := n.Stops[i]
		fmt.Fprintf(&b, "  %s  %s", s.ID, s.Name)
		if s.HasPos {
			fmt.Fprintf(&b, "  (%.5f, %.5f)", s.Lat, s.Lon)
		}
		b.WriteByte('\n')
	}
	return strings.TrimRight(b.String(), "\n")
}

// clock formats a time relative to the query date, rounding to the minute in
// the safe direction: departures down, arrivals up.
func clock(t int32, arrival bool) string {
	if arrival {
		t += 59
	}
	m := t / 60
	s := fmt.Sprintf("%02d:%02d", m/60%24, m%60)
	if d := m / (24 * 60); d > 0 {
		s += fmt.Sprintf(" (+%d day)", d)
	}
	return s
}

func (n *Network) name(i int32) string {
	return fmt.Sprintf("%s [%s]", n.Stops[i].Name, n.Stops[i].ID)
}

func (n *Network) explainNone(origins, dests []int32, date time.Time, depart int32) string {
	head := fmt.Sprintf("NO JOURNEY POSSIBLE from %s to %s leaving at or after %s on %s.",
		n.name(origins[0]), n.name(dests[0]), clock(depart, false), date.Format("Mon 2006-01-02"))
	if !n.anyService(date) && !n.anyService(date.AddDate(0, 0, 1)) {
		return head + "\nThe timetable has no service on this date or the next. Check -date, or whether the feed is out of date."
	}
	if !n.Connected(origins, dests) {
		return head + "\nNo combination of buses in this timetable links these stops, on any day or at any time."
	}
	return head + "\nThe routes do link these stops, but not with the buses running at that time or later\n(searched up to the end of the following day's service)."
}

func (n *Network) anyService(date time.Time) bool {
	for i := range n.Services {
		if n.Services[i].runsOn(date) {
			return true
		}
	}
	return false
}

func (n *Network) print(w io.Writer, j *Journey, dests []int32, date time.Time, depart int32) {
	if len(j.Legs) == 0 {
		fmt.Fprintf(w, "You are already at %s; no bus needed.\n", n.name(j.Origin))
		return
	}
	buses := j.Buses()
	last := j.Legs[len(j.Legs)-1]
	fmt.Fprintf(w, "%s to %s, %s, from %s\n", n.name(j.Origin), n.name(last.To), date.Format("Mon 2006-01-02"), clock(depart, false))
	fmt.Fprintf(w, "Arrive %s, %d bus(es), %d change(s)\n", clock(j.Arrival, true), buses, max(0, buses-1))
	var prev *Leg // previous bus leg
	step := 0
	for i := range j.Legs {
		l := &j.Legs[i]
		step++
		if l.Walk {
			fmt.Fprintf(w, "%2d. Walk from %s to %s (%d min)\n", step, n.name(l.From), n.name(l.To), (l.Arrive-l.Depart+59)/60)
			continue
		}
		p := &n.Patterns[l.Pattern]
		t := &p.Trips[l.Trip]
		wait := ""
		if prev != nil {
			wait = fmt.Sprintf("  (change: %d min after getting off)", (l.Depart-prev.Arrive)/60)
		}
		fmt.Fprintf(w, "%2d. Bus %s towards %s%s\n      %s  board at %s\n      %s  get off at %s\n",
			step, n.Routes[p.Route], t.Headsign, wait,
			clock(l.Depart, false), n.name(l.From), clock(l.Arrive, true), n.name(l.To))
		prev = l
	}
}
