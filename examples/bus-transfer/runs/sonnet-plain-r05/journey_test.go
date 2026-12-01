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

// randomFeed makes messy timetables: overtaking, loops, zero-length hops,
// after-midnight trips, pickup/drop-off bans, walks and forbidden changes.
func randomFeed(r *rand.Rand) (fstest.MapFS, int) {
	stops := 3 + r.Intn(8)
	var st, tr, times, xf strings.Builder
	st.WriteString("stop_id\n")
	for s := 0; s < stops; s++ {
		fmt.Fprintf(&st, "s%d\n", s)
	}
	tr.WriteString("route_id,service_id,trip_id\n")
	times.WriteString("trip_id,stop_id,stop_sequence,arrival_time,departure_time,pickup_type,drop_off_type\n")
	ban := func() int {
		if r.Intn(10) == 0 {
			return 1
		}
		return 0
	}
	for t := 0; t < 1+r.Intn(25); t++ {
		fmt.Fprintf(&tr, "r,v%d,t%d\n", r.Intn(3), t)
		at := []int{0, 8 * 3600, 23 * 3600, 25 * 3600, 49 * 3600}[r.Intn(5)] + 60*r.Intn(90)
		for i := 0; i < 2+r.Intn(5); i++ {
			dep := at + 60*r.Intn(2)*r.Intn(3)
			fmt.Fprintf(&times, "t%d,s%d,%d,%s,%s,%d,%d\n", t, r.Intn(stops), i, hms(at), hms(dep), ban(), ban())
			at = dep + 60*r.Intn(3)*r.Intn(8)
		}
	}
	xf.WriteString("from_stop_id,to_stop_id,transfer_type,min_transfer_time\n")
	for i := 0; i < r.Intn(6); i++ {
		fmt.Fprintf(&xf, "s%d,s%d,%d,%d\n", r.Intn(stops), r.Intn(stops), []int{2, 2, 2, 3}[r.Intn(4)], 60*r.Intn(8))
	}
	// 2026-11-30 .. 2026-12-02 around the query date, each service on some days.
	cal := "service_id,date,exception_type\n"
	for v := 0; v < 3; v++ {
		for _, d := range []string{"20261129", "20261130", "20261201", "20261202"} {
			if r.Intn(4) != 0 {
				cal += fmt.Sprintf("v%d,%s,1\n", v, d)
			}
		}
	}
	return feed(map[string]string{"stops.txt": st.String(), "routes.txt": "route_id\nr\n", "trips.txt": tr.String(),
		"stop_times.txt": times.String(), "transfers.txt": xf.String(), "calendar_dates.txt": cal}), stops
}

// naive repeatedly rides every trip of every day: slow but obviously right.
func naive(n *Network, q Query) (int32, int) {
	best, buses := never, 0
	ready := map[int32]int32{}
	set := func(m map[int32]int32, s, t int32) {
		if old, ok := m[s]; !ok || t < old {
			m[s] = t
		}
	}
	target := func(s, at int32, k int) {
		if slices.Contains(q.To, s) && at < best {
			best, buses = at, k
		}
	}
	for _, o := range q.From {
		target(o, q.Depart, 0)
		set(ready, o, q.Depart)
	}
	for _, o := range q.From {
		for _, w := range n.walks[o] {
			target(w.To, q.Depart+w.Secs, 0)
			set(ready, w.To, q.Depart+w.Secs)
		}
	}
	for k := 1; k <= 40; k++ {
		next := map[int32]int32{}
		for s, t := range ready {
			next[s] = t
		}
		for day := int32(-3); day <= 1; day++ {
			for _, trip := range n.Trips {
				if !n.runs(trip.Service, q.Date.AddDate(0, 0, int(day))) {
					continue
				}
				on := false
				for _, c := range trip.Calls {
					arr := c.Arr + day*daySec
					if on && !c.NoAlight {
						target(c.Stop, arr, k)
						if self := n.selfSecs[c.Stop]; self >= 0 {
							set(next, c.Stop, arr+max(self, q.MinChange))
						}
						for _, w := range n.walks[c.Stop] {
							target(w.To, arr+w.Secs, k)
							set(next, w.To, arr+max(w.Secs, q.MinChange))
						}
					}
					if t, ok := ready[c.Stop]; ok && !c.NoBoard && t <= c.Dep+day*daySec {
						on = true
					}
				}
			}
		}
		ready = next
	}
	return best, buses
}

// check verifies that a returned journey can really be travelled.
func check(t *testing.T, n *Network, q Query, j *Journey) (buses int) {
	at, here := q.Depart, int32(-1)
	var last *Leg
	for i := range j.Legs {
		l := &j.Legs[i]
		if here < 0 && !slices.Contains(q.From, l.From) || here >= 0 && l.From != here || l.Depart < at {
			t.Fatalf("broken chain: %+v", j.Legs)
		}
		if l.Trip < 0 {
			if l.Arrive-l.Depart != n.walkSecs(l.From, l.To) {
				t.Fatalf("bad walk: %+v", j.Legs)
			}
		} else {
			buses++
			if last != nil {
				need := n.selfSecs[l.From]
				if last.To != l.From {
					need = n.walkSecs(last.To, l.From)
				}
				if need < 0 || l.Depart-last.Arrive < max(need, q.MinChange) {
					t.Fatalf("change too tight: %+v", j.Legs)
				}
			}
			last = l
		}
		at, here = l.Arrive, l.To
	}
	if len(j.Legs) > 0 && (!slices.Contains(q.To, here) || at != j.Arrive) {
		t.Fatalf("wrong end: %+v", j)
	}
	return buses
}

func TestAgainstNaive(t *testing.T) {
	r := rand.New(rand.NewSource(1))
	found := 0
	for it := 0; it < 20000; it++ {
		fsys, stops := randomFeed(r)
		n, err := LoadFS(fsys)
		if err != nil {
			t.Fatal(err)
		}
		q := Query{From: []int32{int32(r.Intn(stops))}, To: []int32{int32(r.Intn(stops))},
			Date: time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC),
			Depart: int32([]int{0, 8 * 3600, 23 * 3600}[r.Intn(3)] + 60*r.Intn(30)), MinChange: int32(60 * r.Intn(4))}
		want, wantBuses := naive(n, q)
		j := n.Plan(q)
		got := never
		if j != nil {
			got = j.Arrive
		}
		if got != want {
			t.Fatalf("case %d: arrive %d, want %d", it, got, want)
		}
		if j != nil {
			found++
			if b := check(t, n, q, j); b != wantBuses {
				t.Fatalf("case %d: %d buses, want %d: %+v", it, b, wantBuses, j.Legs)
			}
		}
	}
	t.Logf("%d of 20000 had a journey", found)
}

func TestLoading(t *testing.T) {
	files := map[string]string{
		"stops.txt":       "\ufeffstop_id,stop_name\na,A\nb,B\nc,C\n",
		"routes.txt":      "route_id\nr\n",
		"trips.txt":       "route_id,service_id,trip_id\nr,v,t\n",
		"stop_times.txt":  "trip_id,stop_id,stop_sequence,arrival_time,departure_time\nt,c,9,00:20:00,00:20:00\nt,a,1,00:00:00,00:00:00\nt,b,5,,\n",
		"frequencies.txt": "trip_id,start_time,end_time,headway_secs\nt,06:00:00,07:00:00,1200\n",
	}
	n, err := LoadFS(feed(files))
	if err != nil {
		t.Fatal(err)
	}
	j := n.Plan(Query{From: []int32{1}, To: []int32{2}, Date: time.Now(), Depart: 6*3600 + 15*60})
	if j == nil || j.Arrive != 6*3600+40*60 { // b interpolated to :10 past
		t.Fatalf("got %+v", j)
	}
	delete(files, "frequencies.txt")
	files["stop_times.txt"] = "trip_id,stop_id,stop_sequence,arrival_time,departure_time\nt,a,1,23:50:00,23:50:00\nt,b,2,00:10:00,00:10:00\n"
	if _, err := LoadFS(feed(files)); err == nil || !strings.Contains(err.Error(), "backwards") {
		t.Fatalf("want backwards-time error, got %v", err)
	}
}
