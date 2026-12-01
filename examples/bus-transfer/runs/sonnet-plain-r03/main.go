// Command busplanner finds the earliest-arriving bus journey in a GTFS feed.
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

const (
	exitFound     = 0
	exitNoJourney = 1
	exitError     = 2
)

func main() { os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr)) }

func run(args []string, in io.Reader, out, errOut io.Writer) int {
	fl := flag.NewFlagSet("busplanner", flag.ContinueOnError)
	fl.SetOutput(errOut)
	data := fl.String("data", "", "GTFS directory or .zip (required)")
	from := fl.String("from", "", "start stop: ID or name")
	to := fl.String("to", "", "destination stop: ID or name")
	at := fl.String("at", "", "departure time, HH:MM")
	dateS := fl.String("date", time.Now().Format("2006-01-02"), "travel date, YYYY-MM-DD")
	change := fl.Int("min-change", 3, "minimum minutes needed to change buses")
	if err := fl.Parse(args); err != nil {
		return exitError
	}
	fail := func(err error) int {
		fmt.Fprintln(errOut, "error:", err)
		return exitError
	}
	if fl.NArg() > 0 {
		return fail(fmt.Errorf("unexpected argument %q (quote stop names that contain spaces)", fl.Arg(0)))
	}
	if *data == "" {
		return fail(errors.New("-data is required"))
	}
	single := *from != "" || *to != "" || *at != ""
	if single && (*from == "" || *to == "" || *at == "") {
		return fail(errors.New("give all of -from, -to and -at, or none of them to ask several questions"))
	}
	if *change < 0 || *change > 24*60 {
		return fail(errors.New("-min-change must be between 0 and 1440"))
	}
	date, err := time.Parse("2006-01-02", *dateS)
	if err != nil {
		return fail(fmt.Errorf("bad -date %q (want YYYY-MM-DD)", *dateS))
	}

	started := time.Now()
	feed, err := Load(*data, date)
	if err != nil {
		return fail(err)
	}
	for _, w := range feed.Warnings {
		fmt.Fprintln(errOut, "warning:", w)
	}
	fmt.Fprintf(errOut, "loaded %d stops for %s in %v\n", len(feed.Stops), *dateS, time.Since(started).Round(time.Millisecond))

	ask := func(from, to, at string) int {
		code, err := feed.Answer(out, from, to, at, date, int32(*change*60))
		if err != nil {
			return fail(err)
		}
		return code
	}
	if single {
		return ask(*from, *to, *at)
	}

	fmt.Fprintln(errOut, "enter one question per line as: from;to;HH:MM")
	sc := bufio.NewScanner(in)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" {
			continue
		}
		if p := strings.Split(line, ";"); len(p) == 3 {
			ask(p[0], p[1], p[2])
		} else {
			fail(fmt.Errorf("expected from;to;HH:MM, got %q", line))
		}
	}
	if err := sc.Err(); err != nil {
		return fail(err)
	}
	return exitFound
}

// Answer plans one journey and writes it, or the reason there is none.
func (f *Feed) Answer(w io.Writer, from, to, at string, date time.Time, minChange int32) (int, error) {
	origins, err := f.Find(from)
	if err != nil {
		return exitError, err
	}
	targets, err := f.Find(to)
	if err != nil {
		return exitError, err
	}
	start, err := parseTime(strings.TrimSpace(at))
	if err != nil {
		return exitError, err
	}
	if start >= day {
		return exitError, fmt.Errorf("departure time %q must be before 24:00", at)
	}

	name := func(i int32) string { return fmt.Sprintf("%s [%s]", f.Stops[i].Name, f.Stops[i].ID) }
	legs, arrival, ok := f.Net.Plan(origins, targets, start, minChange)
	if !ok {
		reason := "no combination of buses connects them in time"
		departs, reached := false, false
		for _, s := range origins {
			departs = departs || f.Net.HasDeparture(s, start)
		}
		for _, s := range targets {
			reached = reached || f.served[s]
		}
		if !reached {
			reason = "no bus serves the destination on these days"
		} else if !departs {
			reason = "no bus leaves the start stop after that time"
		}
		fmt.Fprintf(w, "NO JOURNEY from %s to %s leaving at or after %s on %s (searched through the following day): %s.\n",
			name(origins[0]), name(targets[0]), clock(start), date.Format("2006-01-02"), reason)
		return exitNoJourney, nil
	}
	if len(legs) == 0 {
		fmt.Fprintln(w, "You are already at your destination.")
		return exitFound, nil
	}

	changes := len(legs) - 1
	plural := "s"
	if changes == 1 {
		plural = ""
	}
	fmt.Fprintf(w, "Arrive %s (%d change%s)\n", clock(arrival), changes, plural)
	var prevArr int32
	for i, l := range legs {
		r := f.Net.Runs[l.Run]
		t := f.Net.Trips[r.Trip]
		b, a := t.Calls[l.Board], t.Calls[l.Alight]
		if i > 0 {
			fmt.Fprintf(w, "  change at %s: %d min\n", name(b.Stop), (b.Dep+r.Offset-prevArr)/60)
		}
		bus := "bus " + t.Route
		if t.Headsign != "" {
			bus += " towards " + t.Headsign
		}
		fmt.Fprintf(w, "  %s  board %s at %s\n", clock(b.Dep+r.Offset), bus, name(b.Stop))
		prevArr = a.Arr + r.Offset
		fmt.Fprintf(w, "  %s  get off at %s\n", clock(prevArr), name(a.Stop))
	}
	return exitFound, nil
}

// clock formats seconds from the query date's midnight.
func clock(s int32) string {
	days := s / day
	s %= day
	out := fmt.Sprintf("%02d:%02d", s/3600, s/60%60)
	if s%60 != 0 {
		out += fmt.Sprintf(":%02d", s%60)
	}
	if days > 0 {
		out += fmt.Sprintf(" (+%d day)", days)
	}
	return out
}
