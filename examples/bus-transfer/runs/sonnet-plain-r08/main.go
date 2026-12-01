// Command journey finds the earliest arriving bus journey in a GTFS timetable.
package main

import (
	"bufio"
	"errors"
	"flag"
	"fmt"
	"io"
	"math"
	"os"
	"sort"
	"strings"
	"time"
)

const (
	exitFound   = 0
	exitNone    = 1
	exitInvalid = 2
)

func main() { os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr)) }

type app struct {
	net       *Network
	daysAhead int
	out       io.Writer
}

func run(args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	fl := flag.NewFlagSet("journey", flag.ContinueOnError)
	fl.SetOutput(stderr)
	feed := fl.String("feed", "", "GTFS directory or zip file (required)")
	from := fl.String("from", "", "start stop: stop id or name")
	to := fl.String("to", "", "destination stop: stop id or name")
	at := fl.String("time", "", "departure time HH:MM (default: now)")
	date := fl.String("date", "", "departure date YYYY-MM-DD (default: today)")
	change := fl.Float64("change", 3, "minimum minutes needed to change buses")
	days := fl.Int("days", 1, "how many days after the departure date to keep searching")
	if err := fl.Parse(args); err != nil {
		return exitInvalid
	}
	fail := func(msg any) int {
		fmt.Fprintln(stderr, "error:", msg)
		return exitInvalid
	}
	if *feed == "" {
		return fail("-feed is required")
	}
	if !(*change >= 0 && *change <= 1440) {
		return fail("-change must be between 0 and 1440 minutes")
	}
	if *days < 0 || *days > 30 {
		return fail("-days must be between 0 and 30")
	}
	if (*from == "") != (*to == "") {
		return fail("give both -from and -to, or neither for interactive mode")
	}
	start := time.Now()
	in, err := LoadFeed(*feed)
	if err != nil {
		return fail(err)
	}
	for _, w := range in.Warnings {
		fmt.Fprintln(stderr, "warning:", w)
	}
	a := &app{net: NewNetwork(in, int32(math.Round(*change*60))), daysAhead: *days, out: stdout}
	fmt.Fprintf(stderr, "loaded %d stops, %d trips in %v\n", len(in.Stops), len(in.Trips), time.Since(start).Round(time.Millisecond))

	if *from != "" {
		code, err := a.query(*from, *to, *at, *date)
		if err != nil {
			return fail(err)
		}
		return code
	}

	fmt.Fprintln(stderr, "enter queries as: FROM ; TO [; HH:MM [; YYYY-MM-DD]]   (Ctrl-D to quit)")
	sc := bufio.NewScanner(stdin)
	for sc.Scan() {
		if strings.TrimSpace(sc.Text()) == "" {
			continue
		}
		p := strings.Split(sc.Text(), ";")
		for len(p) < 4 {
			p = append(p, "")
		}
		for i := range p {
			p[i] = strings.TrimSpace(p[i])
		}
		if len(p) > 4 || p[0] == "" || p[1] == "" {
			fmt.Fprintln(stdout, "error: expected FROM ; TO [; HH:MM [; YYYY-MM-DD]]")
		} else if _, err := a.query(p[0], p[1], p[2], p[3]); err != nil {
			fmt.Fprintln(stdout, "error:", err)
		}
		fmt.Fprintln(stdout)
	}
	if err := sc.Err(); err != nil {
		return fail(err)
	}
	return exitFound
}

// findStops resolves a stop id or name to the stop(s) it stands for.
func (n *Network) findStops(q string) ([]int32, error) {
	var found []int32
	for i, s := range n.Stops {
		if s.ID == q {
			found = []int32{int32(i)}
			break
		}
	}
	if found == nil {
		for i, s := range n.Stops {
			if strings.EqualFold(s.Name, q) {
				found = append(found, int32(i))
			}
		}
	}
	if found == nil {
		var hints []string
		lq := strings.ToLower(q)
		for _, s := range n.Stops {
			if strings.Contains(strings.ToLower(s.Name), lq) {
				hints = append(hints, fmt.Sprintf("  %s (id %s)", s.Name, s.ID))
				if len(hints) == 10 {
					break
				}
			}
		}
		if hints != nil {
			return nil, fmt.Errorf("unknown stop %q; did you mean:\n%s", q, strings.Join(hints, "\n"))
		}
		return nil, fmt.Errorf("unknown stop %q", q)
	}

	// A station stands for all of its platforms.
	ids := map[string]bool{}
	for _, s := range found {
		ids[n.Stops[s].ID] = true
	}
	set := map[int32]bool{}
	for _, s := range found {
		set[s] = true
	}
	for i, s := range n.Stops {
		if ids[s.Parent] {
			set[int32(i)] = true
		}
	}

	// Stops sharing a name must be the same place, otherwise ask.
	first := n.Stops[found[0]]
	station := func(i int32) string {
		if p := n.Stops[i].Parent; p != "" {
			return p
		}
		return n.Stops[i].ID
	}
	for _, i := range found[1:] {
		s := n.Stops[i]
		near := first.HasPos && s.HasPos && metres(first, s) <= 400
		if !near && station(i) != station(found[0]) {
			var list []string
			for _, k := range found[:min(len(found), 10)] {
				c := n.Stops[k]
				list = append(list, fmt.Sprintf("  id %s (%.5f, %.5f)", c.ID, c.Lat, c.Lon))
			}
			return nil, fmt.Errorf("several different stops are called %q; use a stop id:\n%s", q, strings.Join(list, "\n"))
		}
	}
	var res []int32
	for s := range set {
		res = append(res, s)
	}
	sort.Slice(res, func(i, j int) bool { return res[i] < res[j] })
	return res, nil
}

func metres(a, b Stop) float64 {
	const k = 111320.0
	dy := (a.Lat - b.Lat) * k
	dx := (a.Lon - b.Lon) * k * math.Cos(a.Lat*math.Pi/180)
	return math.Hypot(dx, dy)
}

func (a *app) query(from, to, at, date string) (int, error) {
	now := time.Now()
	day := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, time.UTC)
	if date != "" {
		d, err := time.Parse("2006-01-02", date)
		if err != nil {
			return exitInvalid, fmt.Errorf("bad date %q, expected YYYY-MM-DD", date)
		}
		day = d
	}
	dep := int32(now.Hour()*3600 + now.Minute()*60)
	if at != "" {
		t, err := parseClock(at)
		if err != nil || t >= daySec {
			return exitInvalid, errors.New("bad time " + at + ", expected HH:MM between 00:00 and 23:59")
		}
		dep = t
	}
	o, err := a.net.findStops(from)
	if err != nil {
		return exitInvalid, err
	}
	d, err := a.net.findStops(to)
	if err != nil {
		return exitInvalid, err
	}
	start := time.Now()
	j := a.net.Plan(o, d, day, dep, a.daysAhead)
	took := time.Since(start)
	if j == nil {
		fmt.Fprintf(a.out, "NO JOURNEY from %s to %s leaving %s at %s.\n", a.name(o[0]), a.name(d[0]), day.Format("Mon 2006-01-02"), clock(dep))
		fmt.Fprintln(a.out, "Reason: "+a.why(o, d, day))
	} else {
		a.print(j, o, d, day)
	}
	fmt.Fprintf(a.out, "(searched in %v)\n", took.Round(10*time.Microsecond))
	if j == nil {
		return exitNone, nil
	}
	return exitFound, nil
}

func (a *app) why(o, d []int32, day time.Time) string {
	n := a.net
	served := func(stops []int32) bool {
		for _, s := range stops {
			if len(n.atStop[s]) > 0 || len(n.walks[s]) > 0 {
				return true
			}
		}
		return false
	}
	switch {
	case !served(o):
		return "no bus ever stops at the start stop."
	case !served(d):
		return "no bus ever stops at the destination."
	case !n.Connected(o, d):
		return "no combination of lines leads from the start to the destination, at any time."
	}
	last := day.AddDate(0, 0, a.daysAhead)
	running := false
	for x := day; !x.After(last) && !running; x = x.AddDate(0, 0, 1) {
		for i := range n.Services {
			if n.Services[i].ActiveOn(x) {
				running = true
				break
			}
		}
	}
	span := day.Format("2006-01-02") + " to " + last.Format("2006-01-02")
	if !running {
		return "the timetable has no service at all from " + span + " (check the date and that the feed is current)."
	}
	return "the lines connect these stops, but no buses make the connection after that time (service days searched: " + span + "; see -days)."
}

func (a *app) name(s int32) string {
	st := a.net.Stops[s]
	if st.Name == "" {
		return st.ID
	}
	return st.Name + " [" + st.ID + "]"
}

// clock formats seconds after midnight of the query date.
func clock(t int32) string {
	days := int(math.Floor(float64(t) / daySec))
	t -= int32(days * daySec)
	s := fmt.Sprintf("%02d:%02d", t/3600, t/60%60)
	if t%60 != 0 {
		s += fmt.Sprintf(":%02d", t%60)
	}
	if days != 0 {
		s += fmt.Sprintf(" (%+dd)", days)
	}
	return s
}

func (a *app) print(j *Journey, o, d []int32, day time.Time) {
	if len(j.Legs) == 0 {
		fmt.Fprintln(a.out, "You are already at your destination.")
		return
	}
	buses := j.Buses()
	fmt.Fprintf(a.out, "%s: arrive %s, %d bus(es), %d change(s), %d min after %s\n",
		day.Format("Mon 2006-01-02"), clock(j.Arrival), buses, max(buses-1, 0), (j.Arrival-j.Departure+59)/60, clock(j.Departure))
	rode := false
	for _, l := range j.Legs {
		if l.Walk {
			fmt.Fprintf(a.out, "  Walk from %s to %s (%d min)\n", a.name(l.From), a.name(l.To), (l.Arr-l.Dep+59)/60)
			continue
		}
		if rode {
			fmt.Fprintf(a.out, "  Change at %s\n", a.name(l.From))
		}
		rode = true
		head := ""
		if l.Headsign != "" {
			head = " towards " + l.Headsign
		}
		fmt.Fprintf(a.out, "  Bus %s%s\n    %s  board at %s\n    %s  get off at %s (%d stop(s))\n",
			l.Line, head, clock(l.Dep), a.name(l.From), clock(l.Arr), a.name(l.To), l.StopsRidden)
	}
}
