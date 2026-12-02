package main

import (
	"bufio"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"strings"
	"time"
)

const usage = `usage:
  journey -data FEED -from STOP -to STOP -at HH:MM [-date YYYY-MM-DD] [-change MIN]
  journey -data FEED -i        load once, then answer many queries

FEED is a GTFS directory or .zip. STOP is a stop id or exact stop name.
Exit status: 0 journey found, 1 no journey possible, 2 error.`

var errNoJourney = errors.New("no journey")

func clock(t int32) string {
	days := 0
	for t >= daySec {
		t -= daySec
		days++
	}
	for t < 0 {
		t += daySec
		days--
	}
	s := fmt.Sprintf("%02d:%02d", t/3600, t/60%60)
	if t%60 != 0 {
		s += fmt.Sprintf(":%02d", t%60)
	}
	if days != 0 {
		s += fmt.Sprintf(" (%+dd)", days)
	}
	return s
}

func answer(w io.Writer, n *Network, from, to, at, date string, change int) error {
	if change < 0 || change > 24*60 {
		return errors.New("-change must be between 0 and 1440 minutes")
	}
	q := Query{MinChange: int32(change * 60)}
	var err error
	if q.From, err = n.FindStops(from); err != nil {
		return fmt.Errorf("start: %w", err)
	}
	if q.To, err = n.FindStops(to); err != nil {
		return fmt.Errorf("destination: %w", err)
	}
	if q.Depart, err = parseTime(at); err != nil || q.Depart >= daySec {
		return fmt.Errorf("departure time must be HH:MM between 00:00 and 23:59, got %q", at)
	}
	if date == "" {
		date = time.Now().Format("2006-01-02")
	}
	if q.Date, err = time.Parse("2006-01-02", date); err != nil {
		return fmt.Errorf("date must be YYYY-MM-DD, got %q", date)
	}

	name := func(s int32) string { return fmt.Sprintf("%s [%s]", n.Stops[s].Name, n.Stops[s].ID) }
	j := n.Plan(q)
	if j == nil {
		fmt.Fprintf(w, "NO JOURNEY POSSIBLE from %q to %q leaving %s at %s.\n", from, to, date, clock(q.Depart))
		fmt.Fprintf(w, "Reason: %s\n", n.why(q))
		return errNoJourney
	}
	if len(j.Legs) == 0 {
		fmt.Fprintln(w, "You are already at your destination.")
		return nil
	}
	buses := 0
	for _, l := range j.Legs {
		if l.Trip >= 0 {
			buses++
		}
	}
	fmt.Fprintf(w, "Arrive %s on %s (%d min after %s), %d bus(es), %d change(s)\n",
		clock(j.Arrive), date, (j.Arrive-q.Depart)/60, clock(q.Depart), buses, max(buses-1, 0))
	lastArrive := int32(-1)
	for _, l := range j.Legs {
		if l.Trip < 0 {
			fmt.Fprintf(w, "  Walk   %s -> %s (%d min)\n", name(l.From), name(l.To), (l.Arrive-l.Depart+59)/60)
			continue
		}
		if lastArrive >= 0 {
			fmt.Fprintf(w, "  Change at %s (%d min until next bus)\n", name(l.From), (l.Depart-lastArrive)/60)
		}
		t := n.Trips[l.Trip]
		head := ""
		if t.Headsign != "" {
			head = " towards " + t.Headsign
		}
		fmt.Fprintf(w, "  Bus %s%s (trip %s)\n    %s  %s\n    %s  %s\n",
			t.Route, head, t.ID, clock(l.Depart), name(l.From), clock(l.Arrive), name(l.To))
		lastArrive = l.Arrive
	}
	return nil
}

// why explains a failed search as specifically as it cheaply can.
func (n *Network) why(q Query) string {
	anyService := false
	for _, t := range n.Trips {
		if len(t.Calls) > 1 && (n.runs(t.Service, q.Date) || n.runs(t.Service, q.Date.AddDate(0, 0, 1))) {
			anyService = true
			break
		}
	}
	if !anyService {
		return "no buses run on that date or the next day (is the date covered by the timetable?)."
	}
	served := func(ids []int32, arriving bool) bool {
		want := map[int32]bool{}
		for _, s := range ids {
			want[s] = true
			if !arriving {
				for _, w := range n.walks[s] {
					want[w.To] = true
				}
			}
		}
		for _, t := range n.Trips {
			for i, c := range t.Calls {
				if arriving && i > 0 && !c.NoAlight {
					if want[c.Stop] {
						return true
					}
					for _, w := range n.walks[c.Stop] {
						if want[w.To] {
							return true
						}
					}
				}
				if !arriving && i < len(t.Calls)-1 && !c.NoBoard && want[c.Stop] {
					return true
				}
			}
		}
		return false
	}
	if !served(q.From, false) {
		return "no bus ever picks up at the start stop."
	}
	if !served(q.To, true) {
		return "no bus ever drops off at the destination."
	}
	return "no combination of buses gets there with services of that day or the next, allowing the minimum change time."
}

func main() {
	fl := flag.NewFlagSet("journey", flag.ContinueOnError)
	fl.Usage = func() { fmt.Fprintln(os.Stderr, usage); fl.PrintDefaults() }
	data := fl.String("data", "", "GTFS directory or .zip")
	from := fl.String("from", "", "start stop")
	to := fl.String("to", "", "destination stop")
	at := fl.String("at", "", "departure time HH:MM")
	date := fl.String("date", "", "travel date YYYY-MM-DD (default today)")
	change := fl.Int("change", 3, "minimum minutes to change buses")
	interactive := fl.Bool("i", false, "interactive mode")
	if err := fl.Parse(os.Args[1:]); err != nil {
		os.Exit(2)
	}
	if *data == "" || (!*interactive && (*from == "" || *to == "" || *at == "")) {
		fl.Usage()
		os.Exit(2)
	}
	start := time.Now()
	n, err := Load(*data)
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(2)
	}
	for _, w := range n.Warnings {
		fmt.Fprintln(os.Stderr, "warning:", w)
	}

	if !*interactive {
		err := answer(os.Stdout, n, *from, *to, *at, *date, *change)
		switch {
		case errors.Is(err, errNoJourney):
			os.Exit(1)
		case err != nil:
			fmt.Fprintln(os.Stderr, "error:", err)
			os.Exit(2)
		}
		return
	}

	fmt.Fprintf(os.Stderr, "loaded %d stops, %d trips in %v\nenter: FROM, TO, HH:MM[, YYYY-MM-DD]\n",
		len(n.Stops), len(n.Trips), time.Since(start).Round(time.Millisecond))
	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		p := strings.Split(in.Text(), ",")
		for i := range p {
			p[i] = strings.TrimSpace(p[i])
		}
		if len(p) == 3 {
			p = append(p, *date)
		}
		if len(p) != 4 {
			fmt.Println("expected: FROM, TO, HH:MM[, YYYY-MM-DD]")
			continue
		}
		t := time.Now()
		if err := answer(os.Stdout, n, p[0], p[1], p[2], p[3], *change); err != nil && !errors.Is(err, errNoJourney) {
			fmt.Println("error:", err)
		}
		fmt.Printf("(%v)\n\n", time.Since(t).Round(10*time.Microsecond))
	}
	if err := in.Err(); err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(2)
	}
}
