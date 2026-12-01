package main

import (
	"fmt"
	"math/rand"
	"slices"
	"strings"
	"testing"
	"testing/fstest"
	"time"
)

func hms(t int) string { return fmt.Sprintf("%d:%02d:%02d", t/3600, t/60%60, t%60) }

func feed(files map[string]string) fstest.MapFS {
	m := fstest.MapFS{}
	for k, v := range files {
		m[k] = &fstest.MapFile{Data: []byte(v)}
	}
	return m
}

// randomFeed builds small awkward networks: loops, overtaking, zero-length
// hops, trips past midnight, day-dependent service, one-way walks, no-boarding.
func randomFeed(r *rand.Rand) (fstest.MapFS, int) {
	ns := 3 + r.Intn(8)
	stops, routes, trips, times := "stop_id\n", "route_id\n", "route_id,service_id,trip_id\n", "trip_id,stop_id,stop_sequence,arrival_time,departure_time,pickup_type,drop_off_type\n"
	for i := range ns {
		stops += fmt.Sprintf("%d\n", i)
	}
	id := 0
	for rt := range 1 + r.Intn(6) {
		routes += fmt.Sprintf("r%d\n", rt)
		seq := make([]int, 2+r.Intn(5))
		for i := range seq {
			seq[i] = r.Intn(ns)
		}
		for range 1 + r.Intn(8) {
			svc := []string{"all", "all", "mon", "tue"}[r.Intn(4)]
			trips += fmt.Sprintf("r%d,%s,t%d\n", rt, svc, id)
			t := r.Intn(27*60) * 60
			if r.Intn(2) == 0 {
				t = 8*3600 + r.Intn(120)*60
			}
			for i, s := range seq {
				arr := t
				t += r.Intn(3) * 60
				flag := func() int {
					if r.Intn(10) == 0 {
						return 1
					}
					return 0
				}
				times += fmt.Sprintf("t%d,%d,%d,%s,%s,%d,%d\n", id, s, i, hms(arr), hms(t), flag(), flag())
				t += r.Intn(15) * 60
			}
			id++
		}
	}
	tr := "from_stop_id,to_stop_id,transfer_type,min_transfer_time\n"
	seen := map[[2]int]bool{}
	for range r.Intn(5) {
		a, b := r.Intn(ns), r.Intn(ns)
		if !seen[[2]int{a, b}] {
			seen[[2]int{a, b}] = true
			tr += fmt.Sprintf("%d,%d,%d,%d\n", a, b, []int{2, 2, 2, 3}[r.Intn(4)], r.Intn(8)*60)
		}
	}
	return feed(map[string]string{
		"stops.txt": stops, "routes.txt": routes, "trips.txt": trips, "stop_times.txt": times, "transfers.txt": tr,
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
			"all,1,1,1,1,1,1,1,20260101,20261231\nmon,1,0,0,0,0,0,0,20260101,20261231\ntue,0,1,0,0,0,0,0,20260101,20261231\n",
	}), ns
}

// brute tries every ride on every trip, one more bus per round.
func brute(n *Network, from, to int32, date time.Time, depart int32) (best int32, buses int) {
	best = never
	if from == to {
		return depart, 0
	}
	ready := map[int32]int32{from: depart}
	walkTo := func(a, b int32) (int32, bool) {
		for _, w := range n.walks[a] {
			if w.to == b {
				return w.secs, true
			}
		}
		return 0, false
	}
	if w, ok := walkTo(from, to); ok {
		best = depart + w
	}
	for _, w := range n.walks[from] {
		ready[w.to] = depart + w.secs
	}
	for k := 1; k <= 40; k++ {
		arr := map[int32]int32{}
		for d := -3; d <= 1; d++ {
			off := int32(d * day)
			for _, p := range n.Patterns {
				for _, t := range p.Trips {
					if !n.Services[t.Service].RunsOn(date.AddDate(0, 0, d)) {
						continue
					}
					on := false
					for _, st := range t.Times {
						if on && !st.NoOff {
							if old, ok := arr[st.Stop]; !ok || st.Arr+off < old {
								arr[st.Stop] = st.Arr + off
							}
						}
						if v, ok := ready[st.Stop]; ok && !st.NoBoard && v <= st.Dep+off {
							on = true
						}
					}
				}
			}
		}
		next := map[int32]int32{}
		for s, v := range ready {
			next[s] = v
		}
		set := func(s, v int32) {
			if old, ok := next[s]; !ok || v < old {
				next[s] = v
			}
		}
		for s, a := range arr {
			if s == to && a < best {
				best, buses = a, k
			}
			if w, ok := walkTo(s, to); ok && a+w < best {
				best, buses = a+w, k
			}
			if n.change[s] >= 0 {
				set(s, a+n.change[s])
			}
			for _, w := range n.walks[s] {
				set(w.to, a+max(w.secs, n.minWalk))
			}
		}
		ready = next
	}
	return best, buses
}

// check verifies that the legs really can be travelled.
func check(t *testing.T, n *Network, j Journey, from, to int32, date time.Time) int {
	at, when, buses, rode, walked := from, j.Depart, 0, false, false
	for _, l := range j.Legs {
		if l.From != at || l.Dep < when || l.Arr < l.Dep {
			t.Fatalf("broken legs: %+v", j)
		}
		if l.Trip == nil {
			if walked {
				t.Fatalf("two walks in a row: %+v", j)
			}
			walked = true
		} else {
			if rode && !walked && (n.change[at] < 0 || l.Dep-when < n.change[at]) {
				t.Fatalf("change too short: %+v", j)
			}
			if rode && walked && l.Dep < when {
				t.Fatalf("missed bus after walk: %+v", j)
			}
			ok := false
			for d := -3; d <= 1; d++ {
				off, on := int32(d*day), false
				for _, st := range l.Trip.Times {
					ok = ok || on && st.Stop == l.To && st.Arr+off == l.Arr && !st.NoOff
					on = on || st.Stop == l.From && st.Dep+off == l.Dep && !st.NoBoard && n.Services[l.Trip.Service].RunsOn(date.AddDate(0, 0, d))
				}
			}
			if !ok {
				t.Fatalf("no such ride: %+v", l)
			}
			buses, rode, walked = buses+1, true, false
		}
		at, when = l.To, l.Arr
	}
	if len(j.Legs) > 0 && (at != to || when != j.Arrive) {
		t.Fatalf("does not end at destination: %+v", j)
	}
	return buses
}

func TestAgainstBruteForce(t *testing.T) {
	found, total := 0, 0
	for seed := range 4000 {
		r := rand.New(rand.NewSource(int64(seed)))
		f, ns := randomFeed(r)
		n, err := load(f, Options{Change: int32(r.Intn(5) * 60)})
		if err != nil {
			if strings.Contains(err.Error(), "no usable") {
				continue
			}
			t.Fatal(err)
		}
		date := time.Date(2026, 3, 1+r.Intn(7), 0, 0, 0, 0, time.UTC)
		for range 20 {
			from, to := int32(r.Intn(ns)), int32(r.Intn(ns))
			dep := int32(r.Intn(24*60) * 60)
			if r.Intn(2) == 0 {
				dep = int32(7*3600 + r.Intn(180)*60)
			}
			want, wantBuses := brute(n, from, to, date, dep)
			j, ok := n.Search([]int32{from}, []int32{to}, date, dep, 1)
			total++
			if ok != (want != never) || ok && j.Arrive != want {
				t.Fatalf("seed %d %d->%d at %s: got %v %s, want %s", seed, from, to, hms(int(dep)), ok, hms(int(j.Arrive)), hms(int(want)))
			}
			if ok {
				found++
				if got := check(t, n, j, from, to, date); got != wantBuses {
					t.Fatalf("seed %d: %d buses, want %d: %+v", seed, got, wantBuses, j)
				}
			}
		}
	}
	t.Logf("%d queries, %d with a journey", total, found)
}

func TestLoadingAndNames(t *testing.T) {
	f := feed(map[string]string{
		"stops.txt":          "\xef\xbb\xbfstop_id,stop_name,stop_lat,stop_lon\nA,Alpha,52,4\nB1,Beta,52.01,4\nB2,Beta,52.0105,4\nC,Gamma,52.02,4\n",
		"routes.txt":         "route_id,route_short_name\n1,1\n2,2\n",
		"trips.txt":          "route_id,service_id,trip_id\n1,s,x\n2,s,y\n",
		"stop_times.txt":     "trip_id,stop_id,stop_sequence,arrival_time,departure_time\nx,B1,20,,\nx,A,10,8:00,8:00\nx,C,30,8:20,8:20\ny,B2,1,8:30,8:30\ny,A,2,8:40,8:40\n",
		"calendar_dates.txt": "service_id,date,exception_type\ns,20260302,1\n",
		"frequencies.txt":    "trip_id,start_time,end_time,headway_secs\ny,9:00,10:00,1200\n",
	})
	n, err := load(f, Options{Change: 180, WalkRadius: 100, WalkSpeed: 1})
	if err != nil {
		t.Fatal(err)
	}
	b, err := n.FindStops("beta")
	if err != nil || len(b) != 2 {
		t.Fatal(b, err)
	}
	date := time.Date(2026, 3, 2, 0, 0, 0, 0, time.UTC)
	a, _ := n.FindStops("A")
	j, ok := n.Search(a, b, date, 7*3600, 0)
	if !ok || j.Arrive != 8*3600+600 {
		t.Fatal("estimated time:", ok, j)
	}
	// Walk B1->B2 (about 56 m) then the 09:00 frequency departure.
	j, ok = n.Search([]int32{1}, a, date, 8*3600+1200, 0)
	if !ok || j.Arrive != 9*3600+600 || len(j.Legs) != 2 || j.Legs[0].Trip != nil {
		t.Fatal("walk + frequency:", ok, j)
	}
	if _, ok := n.Search(a, []int32{3}, date.AddDate(0, 0, 1), 0, 0); ok {
		t.Fatal("nothing runs that day")
	}
	if !slices.ContainsFunc(n.Warnings, func(s string) bool { return strings.Contains(s, "estimated") }) {
		t.Fatal(n.Warnings)
	}
}

func BenchmarkBigCity(b *testing.B) {
	// 150x150 grid of stops, a route each way along every street, every 10 minutes.
	const side = 150
	var stops, routes, trips, times strings.Builder
	stops.WriteString("stop_id\n")
	routes.WriteString("route_id\n")
	trips.WriteString("route_id,service_id,trip_id\n")
	times.WriteString("trip_id,stop_id,stop_sequence,arrival_time,departure_time\n")
	for i := range side * side {
		fmt.Fprintf(&stops, "%d\n", i)
	}
	id := 0
	for line := range 4 * side {
		fmt.Fprintf(&routes, "%d\n", line)
		for dep := 5 * 3600; dep < 24*3600; dep += 600 {
			fmt.Fprintf(&trips, "%d,s,%d\n", line, id)
			for k := range side {
				p := k
				if line%2 == 1 {
					p = side - 1 - k
				}
				s := line/4*side + p
				if line%4 >= 2 {
					s = p*side + line/4
				}
				at := hms(dep + line%7*60 + k*90)
				fmt.Fprintf(&times, "%d,%d,%d,%s,%s\n", id, s, k, at, at)
			}
			id++
		}
	}
	f := feed(map[string]string{"stops.txt": stops.String(), "routes.txt": routes.String(), "trips.txt": trips.String(),
		"stop_times.txt": times.String(), "calendar_dates.txt": "service_id,date,exception_type\ns,20260302,1\ns,20260303,1\n"})
	start := time.Now()
	n, err := load(f, Options{Change: 180})
	if err != nil {
		b.Fatal(err)
	}
	b.Logf("%d stops, %d trips, %d stop times, loaded in %v", side*side, id, id*side, time.Since(start))
	r := rand.New(rand.NewSource(1))
	date := time.Date(2026, 3, 2, 0, 0, 0, 0, time.UTC)
	b.ResetTimer()
	for range b.N {
		n.Search([]int32{int32(r.Intn(side * side))}, []int32{int32(r.Intn(side * side))}, date, 8*3600, 1)
	}
}
