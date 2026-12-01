package main

import (
	"bytes"
	"fmt"
	"math/rand"
	"strings"
	"testing"
	"testing/fstest"
	"time"
)

func hms(t int) string { return fmt.Sprintf("%02d:%02d:%02d", t/3600, t/60%60, t%60) }

// randomFeed makes small, nasty timetables: overtaking, loops, zero-length
// hops, trips past midnight, boarding bans, calendars, walks and stations.
func randomFeed(rng *rand.Rand) fstest.MapFS {
	ns := 3 + rng.Intn(10)
	var stops, routes, trips, times, transfers, cal strings.Builder
	stops.WriteString("stop_id,parent_station\nP,\n")
	for i := 0; i < ns; i++ {
		parent := ""
		if rng.Intn(6) == 0 {
			parent = "P"
		}
		fmt.Fprintf(&stops, "s%d,%s\n", i, parent)
	}
	cal.WriteString("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
		"all,1,1,1,1,1,1,1,20260101,20271231\nwk,1,1,1,1,1,0,0,20260101,20271231\nwe,0,0,0,0,0,1,1,20260101,20271231\n")
	routes.WriteString("route_id\n")
	trips.WriteString("route_id,service_id,trip_id\n")
	times.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type\n")
	id := 0
	for r := 0; r < 1+rng.Intn(6); r++ {
		fmt.Fprintf(&routes, "r%d\n", r)
		path := make([]int, 2+rng.Intn(6))
		for i := range path {
			path[i] = rng.Intn(ns)
		}
		bans := make([][2]int, len(path))
		for i := range bans {
			if rng.Intn(10) == 0 {
				bans[i][rng.Intn(2)] = 1
			}
		}
		for k := 0; k < 1+rng.Intn(8); k++ {
			id++
			fmt.Fprintf(&trips, "r%d,%s,t%d\n", r, []string{"all", "all", "wk", "we"}[rng.Intn(4)], id)
			t := rng.Intn(30*60) * 60
			if rng.Intn(2) == 0 {
				t = 8*3600 + rng.Intn(120)*60
			}
			for i, s := range path {
				a := t
				t += rng.Intn(2) * rng.Intn(4) * 60
				fmt.Fprintf(&times, "t%d,%s,%s,s%d,%d,%d,%d\n", id, hms(a), hms(t), s, i, bans[i][0], bans[i][1])
				t += rng.Intn(12) * 60
			}
		}
	}
	transfers.WriteString("from_stop_id,to_stop_id,transfer_type,min_transfer_time\n")
	for k := 0; k < rng.Intn(6); k++ {
		fmt.Fprintf(&transfers, "s%d,s%d,%d,%d\n", rng.Intn(ns), rng.Intn(ns), []int{0, 2, 2, 3}[rng.Intn(4)], rng.Intn(10)*60)
	}
	f := func(s string) *fstest.MapFile { return &fstest.MapFile{Data: []byte(s)} }
	return fstest.MapFS{"stops.txt": f(stops.String()), "routes.txt": f(routes.String()), "trips.txt": f(trips.String()),
		"stop_times.txt": f(times.String()), "transfers.txt": f(transfers.String()), "calendar.txt": f(cal.String())}
}

// bruteForce is a deliberately naive solver: each round rides every trip of
// every day once. It shares no search code with Plan.
func bruteForce(n *Network, from, to int32, date time.Time, depart int32) (arrival int32, buses int) {
	if from == to {
		return depart, 0
	}
	ready := map[int32]int32{from: depart}
	arrival = never
	improve := func(m map[int32]int32, s, t int32) {
		if old, ok := m[s]; !ok || t < old {
			m[s] = t
		}
	}
	for _, w := range n.walks[from] {
		improve(ready, w.To, depart+w.Seconds)
		if w.To == to {
			arrival = depart + w.Seconds
		}
	}
	for round := 1; round <= 60; round++ {
		next := map[int32]int32{}
		for s, t := range ready {
			next[s] = t
		}
		for off := -3; off <= 1; off++ {
			d := date.AddDate(0, 0, off)
			shift := int32(off * daySeconds)
			for _, p := range n.Patterns {
				for _, t := range p.Trips {
					if !n.Services[t.Service].runsOn(d) {
						continue
					}
					on := false
					for i, s := range p.Stops {
						if on && p.CanExit[i] {
							at := t.Arr[i] + shift
							reach := func(s, at int32) {
								if s == to && at < arrival {
									arrival, buses = at, round
								}
							}
							reach(s, at)
							if n.change[s] != never {
								improve(next, s, at+n.change[s])
							}
							for _, w := range n.walks[s] {
								reach(w.To, at+w.Seconds)
								improve(next, w.To, at+max(w.Seconds, n.minChange))
							}
						}
						if r, ok := ready[s]; ok && p.CanBoard[i] && r <= t.Dep[i]+shift {
							on = true
						}
					}
				}
			}
		}
		changed := len(next) != len(ready)
		for s, t := range next {
			changed = changed || ready[s] != t
		}
		ready = next
		if !changed {
			break
		}
	}
	return
}

// checkLegs verifies that a journey can really be travelled.
func checkLegs(t *testing.T, n *Network, j *Journey, from, to int32, date time.Time, depart int32) {
	t.Helper()
	at, where, arrived := depart, from, depart
	rode, walked := false, int32(-1)
	for _, l := range j.Legs {
		if l.From != where {
			t.Fatalf("legs do not join: %+v", j.Legs)
		}
		where = l.To
		if l.Walk {
			ok := false
			for _, w := range n.walks[l.From] {
				ok = ok || (w.To == l.To && w.Seconds == l.Arrive-l.Depart)
			}
			if !ok || walked >= 0 || l.Depart != arrived {
				t.Fatalf("bad walk: %+v", j.Legs)
			}
			walked, arrived = l.Arrive-l.Depart, l.Arrive
			continue
		}
		switch {
		case walked >= 0 && rode:
			at = arrived - walked + max(walked, n.minChange)
		case walked >= 0:
			at = arrived
		case rode:
			if n.change[l.From] == never {
				t.Fatalf("change where forbidden: %+v", j.Legs)
			}
			at = arrived + n.change[l.From]
		}
		if l.Depart < at {
			t.Fatalf("not enough time to board (ready %d): %+v", at, j.Legs)
		}
		p := &n.Patterns[l.Pattern]
		tr := &p.Trips[l.Trip]
		found := false
		for off := -3; off <= 1; off++ {
			if !n.Services[tr.Service].runsOn(date.AddDate(0, 0, off)) {
				continue
			}
			sh := int32(off * daySeconds)
			for a := range p.Stops {
				for b := a + 1; b < len(p.Stops); b++ {
					found = found || (p.Stops[a] == l.From && p.CanBoard[a] && tr.Dep[a]+sh == l.Depart &&
						p.Stops[b] == l.To && p.CanExit[b] && tr.Arr[b]+sh == l.Arrive)
				}
			}
		}
		if !found {
			t.Fatalf("no such ride: %+v", l)
		}
		rode, walked, arrived = true, -1, l.Arrive
	}
	if where != to || arrived != j.Arrival {
		t.Fatalf("ends at %d/%d, want %d/%d: %+v", where, arrived, to, j.Arrival, j.Legs)
	}
}

func TestAgainstBruteForce(t *testing.T) {
	found, none := 0, 0
	for seed := 0; seed < 20000; seed++ {
		rng := rand.New(rand.NewSource(int64(seed)))
		n, err := LoadFS(randomFeed(rng), int32(rng.Intn(5)*60))
		if err != nil {
			t.Fatalf("seed %d: %v", seed, err)
		}
		for q := 0; q < 20; q++ {
			from, to := int32(1+rng.Intn(len(n.Stops)-1)), int32(1+rng.Intn(len(n.Stops)-1))
			date := time.Date(2026, 12, 1+rng.Intn(7), 0, 0, 0, 0, time.UTC)
			depart := int32(rng.Intn(24*60)) * 60
			if q%2 == 0 {
				depart = int32(7*3600 + rng.Intn(120)*60)
			}
			want, buses := bruteForce(n, from, to, date, depart)
			j := n.Plan([]int32{from}, []int32{to}, date, depart)
			if j == nil {
				none++
				if want != never {
					t.Fatalf("seed %d q %d: found nothing, want arrival %d", seed, q, want)
				}
				continue
			}
			found++
			if j.Arrival != want || j.Buses() != buses {
				t.Fatalf("seed %d q %d: arrival %d with %d buses, want %d with %d", seed, q, j.Arrival, j.Buses(), want, buses)
			}
			checkLegs(t, n, j, from, to, date, depart)
			if !n.Connected([]int32{from}, []int32{to}) {
				t.Fatalf("seed %d q %d: Connected is false but a journey exists", seed, q)
			}
		}
	}
	t.Logf("%d journeys, %d impossible", found, none)
}

func TestExample(t *testing.T) {
	cases := []struct {
		args []string
		code int
		want []string
	}{
		// 1a reaches Market 08:10; 2a leaves 08:11, too tight for 3 minutes.
		{[]string{"-from", "CEN", "-to", "AIR", "-time", "08:00"}, 0, []string{"Arrive 09:15", "2 bus(es)"}},
		{[]string{"-from", "CEN", "-to", "AIR", "-time", "08:00", "-change", "1"}, 0, []string{"Arrive 08:45"}},
		{[]string{"-from", "central station", "-to", "Airport", "-time", "20:00"}, 0, []string{"Arrive 00:30 (+1 day)"}},
		{[]string{"-from", "CEN", "-to", "DEP", "-time", "08:00"}, 1, []string{"NO JOURNEY POSSIBLE", "on any day"}},
		{[]string{"-from", "AIR", "-to", "CEN", "-time", "08:00"}, 1, []string{"NO JOURNEY POSSIBLE"}},
		{[]string{"-from", "CEN", "-to", "CEN"}, 0, []string{"already at"}},
		{[]string{"-from", "CEN", "-to", "AIR", "-date", "2030-01-01"}, 1, []string{"no service on this date"}},
		{[]string{"-from", "nowhere", "-to", "CEN"}, 2, []string{"no stop"}},
	}
	for _, c := range cases {
		var out bytes.Buffer
		args := append([]string{"-feed", "example", "-date", "2026-12-01"}, c.args...)
		code := run(args, strings.NewReader(""), &out, &out)
		if code != c.code {
			t.Errorf("%v: exit %d, want %d\n%s", c.args, code, c.code, &out)
		}
		for _, w := range c.want {
			if !strings.Contains(out.String(), w) {
				t.Errorf("%v: output lacks %q\n%s", c.args, w, &out)
			}
		}
	}
}

func TestMessyInput(t *testing.T) {
	f := func(s string) *fstest.MapFile { return &fstest.MapFile{Data: []byte(s)} }
	n, err := LoadFS(fstest.MapFS{
		"stops.txt":  f("\xef\xbb\xbfstop_id,stop_name\nA,A\nB,B\nC,C\n"),
		"routes.txt": f("route_id\nr\n"),
		"trips.txt":  f("route_id,trip_id\nr,ok\nr,back\nr,every\n"),
		"stop_times.txt": f("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"ok,8:20:00,8:20:00,C,30\nok,8:00:00,8:00:00,A,10\nok,,,B,20\n" +
			"back,09:00:00,09:00:00,A,1\nback,08:00:00,08:00:00,B,2\n" +
			"every,00:00:00,00:00:00,C,1\nevery,00:05:00,00:05:00,A,2\n"),
		"frequencies.txt": f("trip_id,start_time,end_time,headway_secs\nevery,10:00:00,11:00:00,600\n"),
	}, 180)
	if err != nil {
		t.Fatal(err)
	}
	date := time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)
	if j := n.Plan([]int32{0}, []int32{1}, date, 8*3600); j == nil || j.Arrival != 8*3600+600 {
		t.Errorf("interpolated stop: %+v", j)
	}
	if j := n.Plan([]int32{2}, []int32{0}, date, 10*3600+60); j == nil || j.Arrival != 10*3600+900 {
		t.Errorf("frequency trip: %+v", j)
	}
	if w := strings.Join(n.Warnings, "\n"); !strings.Contains(w, "back: times go backwards") {
		t.Errorf("warnings: %s", w)
	}
}
