// Command busplan finds the journey that arrives earliest between two stops of
// a GTFS bus network.
//
//	busplan -gtfs ./city-gtfs -from "Central Station" -to "General Hospital" \
//	        -date 2026-11-30 -time 08:15 -min-change 3m
package main

import (
	"flag"
	"fmt"
	"os"
	"strings"
	"time"

	"busplan/internal/gtfs"
	"busplan/internal/network"
)

func main() {
	os.Exit(run(os.Args[1:], os.Stdout, os.Stderr))
}

func run(args []string, out, errw *os.File) int {
	fs := flag.NewFlagSet("busplan", flag.ContinueOnError)
	fs.SetOutput(errw)
	dir := fs.String("gtfs", "", "folder containing the GTFS text files (required)")
	from := fs.String("from", "", "origin stop: stop_id or stop name (required)")
	to := fs.String("to", "", "destination stop: stop_id or stop name (required)")
	date := fs.String("date", "", "service date YYYY-MM-DD (default: today)")
	at := fs.String("time", "", "earliest departure HH:MM or HH:MM:SS (default: now)")
	minChange := fs.Duration("min-change", 3*time.Minute, "minimum time needed to change buses")
	maxWalk := fs.Float64("max-walk", 400, "walking distance in metres for links between nearby stops (0 disables)")
	walkSpeed := fs.Float64("walk-speed", 1.2, "walking speed in metres per second")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	if *dir == "" || *from == "" || *to == "" {
		fmt.Fprintln(errw, "usage: busplan -gtfs DIR -from STOP -to STOP [-date YYYY-MM-DD] [-time HH:MM]")
		fs.PrintDefaults()
		return 2
	}

	now := time.Now()
	day := now
	if *date != "" {
		d, err := time.ParseInLocation("2006-01-02", *date, time.Local)
		if err != nil {
			fmt.Fprintf(errw, "bad -date %q: want YYYY-MM-DD\n", *date)
			return 2
		}
		day = d
	}
	depart, err := parseClock(*at, now)
	if err != nil {
		fmt.Fprintln(errw, err)
		return 2
	}
	if *minChange < 0 {
		fmt.Fprintln(errw, "-min-change must not be negative")
		return 2
	}

	opt := gtfs.DefaultOptions()
	opt.MaxWalkMeters = *maxWalk
	opt.WalkSpeedMps = *walkSpeed
	start := time.Now()
	net, rep, err := gtfs.Load(*dir, opt)
	if err != nil {
		fmt.Fprintln(errw, "loading feed:", err)
		return 1
	}
	loadTime := time.Since(start)
	if rep.Skipped > 0 {
		fmt.Fprintf(errw, "note: %d feed rows were skipped; first problems:\n", rep.Skipped)
		for _, w := range rep.Warnings[:min(5, len(rep.Warnings))] {
			fmt.Fprintln(errw, "  -", w)
		}
	}

	origins, err := resolve(net, *from, "origin")
	if err != nil {
		fmt.Fprintln(errw, err)
		return 2
	}
	dests, err := resolve(net, *to, "destination")
	if err != nil {
		fmt.Fprintln(errw, err)
		return 2
	}

	q := network.Query{
		From:      origins,
		To:        dests,
		Date:      day,
		Depart:    depart,
		MinChange: int32(minChange.Seconds()),
	}
	start = time.Now()
	res := net.Plan(q)
	planTime := time.Since(start)

	if res.Journey == nil {
		fmt.Fprintln(out, res.Reason)
		fmt.Fprintf(errw, "(loaded %d connections in %v; searched in %v)\n",
			net.NumConnections(), loadTime.Round(time.Millisecond), planTime.Round(time.Microsecond))
		return 1
	}
	printJourney(out, net, q, res.Journey)
	fmt.Fprintf(errw, "(searched %d connections in %v)\n", net.NumConnections(), planTime.Round(time.Microsecond))
	return 0
}

// resolve finds the stops named by s, or explains why none match.
func resolve(net *network.Network, s, role string) ([]int32, error) {
	ids := net.FindStops(s)
	if len(ids) > 0 {
		return ids, nil
	}
	msg := fmt.Sprintf("no %s stop matches %q", role, s)
	if sug := net.SuggestStops(s, 8); len(sug) > 0 {
		var names []string
		for _, i := range sug {
			names = append(names, fmt.Sprintf("%q (%s)", net.Stops[i].Name, net.Stops[i].ID))
		}
		msg += "; stops containing that text: " + strings.Join(names, ", ")
	}
	return nil, fmt.Errorf("%s", msg)
}

// parseClock reads HH:MM or HH:MM:SS. An empty value means the current time.
func parseClock(s string, now time.Time) (int32, error) {
	if s == "" {
		return int32(now.Hour()*3600 + now.Minute()*60 + now.Second()), nil
	}
	var h, m, sec int
	n, _ := fmt.Sscanf(s, "%d:%d:%d", &h, &m, &sec)
	if n < 2 {
		n, _ = fmt.Sscanf(s, "%d:%d", &h, &m)
		if n < 2 {
			return 0, fmt.Errorf("bad -time %q: want HH:MM or HH:MM:SS", s)
		}
	}
	if h < 0 || h > 47 || m < 0 || m > 59 || sec < 0 || sec > 59 {
		return 0, fmt.Errorf("bad -time %q: out of range", s)
	}
	return int32(h*3600 + m*60 + sec), nil
}

func printJourney(out *os.File, net *network.Network, q network.Query, j *network.Journey) {
	if len(j.Legs) == 0 {
		fmt.Fprintln(out, "Origin and destination are the same stop; no travel needed.")
		return
	}
	dur := j.Arrive - j.Depart
	fmt.Fprintf(out, "Earliest arrival %s (%s after leaving %s), %d leg(s)\n\n",
		network.Clock(j.Arrive), durText(dur), network.Clock(j.Depart), len(j.Legs))

	rides := 0
	for i, l := range j.Legs {
		from := net.Stops[l.From].Name
		to := net.Stops[l.To].Name
		switch l.Kind {
		case network.Walk:
			fmt.Fprintf(out, "  Walk   %s -> %s  %s-%s (%s)\n", from, to,
				network.Clock(l.Dep), network.Clock(l.Arr), durText(l.Arr-l.Dep))
		case network.Ride:
			rides++
			name := l.Route
			if name == "" {
				name = l.TripID
			}
			fmt.Fprintf(out, "  Bus %s  board %s at %s, alight %s at %s\n",
				name, from, network.Clock(l.Dep), to, network.Clock(l.Arr))
		}
		if i+1 < len(j.Legs) {
			next := j.Legs[i+1]
			wait := next.Dep - l.Arr
			switch {
			case l.Kind == network.Ride && next.Kind == network.Ride:
				fmt.Fprintf(out, "  Change at %s: wait %s\n", to, durText(wait))
			case l.Kind == network.Ride && next.Kind == network.Walk:
				fmt.Fprintf(out, "  Change at %s: walk on to %s\n", to, net.Stops[next.To].Name)
			case l.Kind == network.Walk && next.Kind == network.Ride:
				fmt.Fprintf(out, "  Change at %s: wait %s\n", net.Stops[next.From].Name, durText(wait))
			}
		}
	}
	fmt.Fprintf(out, "\n%d bus(es), arriving at %s on %s\n", rides,
		net.Stops[j.Legs[len(j.Legs)-1].To].Name, q.Date.Format("2006-01-02"))
}

func durText(sec int32) string {
	if sec < 60 {
		return fmt.Sprintf("%ds", sec)
	}
	return fmt.Sprintf("%dm%02ds", sec/60, sec%60)
}
