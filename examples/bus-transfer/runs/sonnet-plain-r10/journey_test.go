package main

import (
	"fmt"
	"math/rand"
	"strings"
	"testing"
	"testing/fstest"
	"time"
)

var date = time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC) // a Tuesday

func hm(t int) string { return fmt.Sprintf("%02d:%02d:00", t/60, t%60) }

func feed(files map[string]string) fstest.MapFS {
	m := fstest.MapFS{}
	for k, v := range files {
		m[k] = &fstest.MapFile{Data: []byte(v)}
	}
	return m
}

// brute is a deliberately naive solver: relax every trip until nothing changes.
func brute(n *Network, from, to int32, depart int32) int32 {
	if from == to {
		return depart
	}
	ready := make([]int32, len(n.Stops))
	for i := range ready {
		ready[i] = never
	}
	ready[from] = depart
	best := never
	for _, w := range n.walks[from] {
		ready[w.To] = min(ready[w.To], depart+w.Plain)
		if w.To == to {
			best = min(best, depart+w.Plain)
		}
	}
	for changed := true; changed; {
		changed = false
		lower := func(v *int32, t int32) {
			if t < *v {
				*v, changed = t, true
			}
		}
		for _, p := range n.Patterns {
			for _, t := range p.Trips {
				for off := int32(-2 * day); off < 2*day; off += day {
					if n.hasCalendar && !n.services[t.Service].runs(date.AddDate(0, 0, int(off/day))) {
						continue
					}
					on := false
					for _, c := range t.Calls {
						if on && !c.NoDrop {
							a := c.Arr + off
							if c.Stop == to {
								lower(&best, a)
							}
							if n.change[c.Stop] != never {
								lower(&ready[c.Stop], a+n.change[c.Stop])
							}
							for _, w := range n.walks[c.Stop] {
								lower(&ready[w.To], a+w.Ride)
								if w.To == to {
									lower(&best, a+w.Plain)
								}
							}
						}
						if !c.NoPick && c.Dep+off >= ready[c.Stop] {
							on = true
						}
					}
				}
			}
		}
	}
	return best
}

// randomFeed includes overtaking, loops, zero-length hops, after-midnight times,
// pickup/drop-off bans, walking links and several service calendars.
func randomFeed(r *rand.Rand) fstest.MapFS {
	stops := 3 + r.Intn(12)
	var s, tr, st, xf strings.Builder
	s.WriteString("stop_id\n")
	for i := 0; i < stops; i++ {
		fmt.Fprintf(&s, "s%d\n", i)
	}
	tr.WriteString("route_id,service_id,trip_id\n")
	st.WriteString("trip_id,stop_id,stop_sequence,arrival_time,departure_time,pickup_type,drop_off_type\n")
	id := 0
	for route := 0; route < 1+r.Intn(6); route++ {
		seq := make([]int, 2+r.Intn(6))
		for i := range seq {
			seq[i] = r.Intn(stops)
		}
		for k := 0; k < 1+r.Intn(8); k++ {
			fmt.Fprintf(&tr, "r,%s,t%d\n", []string{"all", "tue", "mon", "wed"}[r.Intn(4)], id)
			t := r.Intn(27 * 60)
			for i, x := range seq {
				a := t
				t += r.Intn(3)
				ban := func() int {
					if r.Intn(10) == 0 {
						return 1
					}
					return 0
				}
				fmt.Fprintf(&st, "t%d,s%d,%d,%s,%s,%d,%d\n", id, x, i, hm(a), hm(t), ban(), ban())
				t += r.Intn(40)
			}
			id++
		}
	}
	xf.WriteString("from_stop_id,to_stop_id,transfer_type,min_transfer_time\n")
	for i := 0; i < r.Intn(5); i++ {
		fmt.Fprintf(&xf, "s%d,s%d,%d,%d\n", r.Intn(stops), r.Intn(stops), []int{2, 2, 2, 3}[r.Intn(4)], 60*r.Intn(12))
	}
	return feed(map[string]string{
		"stops.txt": s.String(), "routes.txt": "route_id\nr\n", "trips.txt": tr.String(),
		"stop_times.txt": st.String(), "transfers.txt": xf.String(),
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
			"all,1,1,1,1,1,1,1,20260101,20271231\ntue,0,1,0,0,0,0,0,20260101,20271231\n" +
			"mon,1,0,0,0,0,0,0,20260101,20271231\nwed,0,0,1,0,0,0,0,20260101,20271231\n",
	})
}

// check verifies that a journey can actually be ridden.
func check(t *testing.T, n *Network, j *Journey, from, to, depart int32) {
	at, free, rode := from, depart, false
	var walked *Walk
	for i, l := range j.Legs {
		if l.From != at {
			t.Fatalf("leg %d starts at the wrong stop: %+v", i, j.Legs)
		}
		at = l.To
		if l.Trip == nil {
			for _, w := range n.walks[l.From] {
				if w.To == l.To {
					found := w
					walked = &found
				}
			}
			if walked == nil {
				t.Fatal("walk without a link")
			}
			continue
		}
		need := free
		switch {
		case walked != nil && rode:
			need += walked.Ride
		case walked != nil:
			need += walked.Plain
		case rode:
			need += n.change[l.From]
		}
		if l.Dep < need || l.Arr < l.Dep {
			t.Fatalf("leg %d cannot be caught: %+v", i, l)
		}
		free, rode, walked = l.Arr, true, nil
	}
	if walked != nil {
		free += walked.Plain
	}
	if at != to || free != j.Arrive {
		t.Fatalf("journey ends at %d at %d, claims %d at %d", at, free, to, j.Arrive)
	}
}

func TestAgainstBruteForce(t *testing.T) {
	possible, total := 0, 0
	for seed := 0; seed < 4000; seed++ {
		r := rand.New(rand.NewSource(int64(seed)))
		n, err := load(randomFeed(r), int32(60*r.Intn(6)))
		if err != nil {
			t.Fatal(err)
		}
		for q := 0; q < 20; q++ {
			a, b := int32(r.Intn(len(n.Stops))), int32(r.Intn(len(n.Stops)))
			dep := int32(60 * r.Intn(24*60))
			want := brute(n, a, b, dep)
			j := n.Plan([]int32{a}, []int32{b}, date, dep, 2)
			got := never
			if j != nil {
				got = j.Arrive
				check(t, n, j, a, b, dep)
				possible++
			}
			total++
			if got != want {
				t.Fatalf("seed %d, %d->%d at %d: got %d, want %d", seed, a, b, dep, got, want)
			}
		}
	}
	t.Logf("%d queries, %d with a journey", total, possible)
}

func TestExampleAndChangeTime(t *testing.T) {
	for _, c := range []struct {
		change int32
		want   string
	}{{120, "08:45"}, {180, "09:18"}} { // the connection at Central is exactly 2 minutes
		n, err := Load("example", c.change)
		if err != nil {
			t.Fatal(err)
		}
		a, _ := n.FindStops("Airport")
		e, _ := n.FindStops("E")
		j := n.Plan(a, e, date, 8*3600, 1)
		if j == nil || clock(j.Arrive) != c.want {
			t.Fatalf("change %d: %+v", c.change, j)
		}
		var out strings.Builder
		if code := n.answer(&out, "A", "X", "08:00", "2026-12-01", 2); code != 2 || !strings.Contains(out.String(), "NO JOURNEY POSSIBLE") {
			t.Fatal(code, out.String())
		}
	}
}

func TestFrequenciesAndUntimedStops(t *testing.T) {
	n, err := load(feed(map[string]string{
		"stops.txt":       "stop_id\na\nb\nc\n",
		"routes.txt":      "route_id\nr\n",
		"trips.txt":       "route_id,service_id,trip_id\nr,s,t\n",
		"stop_times.txt":  "trip_id,stop_id,stop_sequence,arrival_time,departure_time\nt,a,1,00:00,00:00\nt,b,2,,\nt,c,3,00:20,00:20\n",
		"frequencies.txt": "trip_id,start_time,end_time,headway_secs\nt,06:00,07:00,900\n",
	}), 180)
	if err != nil {
		t.Fatal(err)
	}
	j := n.Plan([]int32{0}, []int32{1}, date, 6*3600+60, 1)
	if j == nil || clock(j.Arrive) != "06:25" {
		t.Fatalf("%+v", j)
	}
}
