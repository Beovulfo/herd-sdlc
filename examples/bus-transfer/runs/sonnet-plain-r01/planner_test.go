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

var monday = time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC)

type visit struct {
	stop, arr, dep int
	board, alight  bool
}

func hms(t int) string { return fmt.Sprintf("%d:%02d:%02d", t/3600, t/60%60, t%60) }

func feed(stops int, trips [][]visit, service []string) fstest.MapFS {
	s, tr, st := "stop_id,stop_name\n", "trip_id,route_id,service_id\n", "trip_id,stop_id,stop_sequence,arrival_time,departure_time,pickup_type,drop_off_type\n"
	for i := 0; i < stops; i++ {
		s += fmt.Sprintf("%d,Stop %d\n", i, i)
	}
	no := map[bool]string{true: "0", false: "1"}
	for i, t := range trips {
		tr += fmt.Sprintf("t%d,r,%s\n", i, service[i])
		for j, v := range t {
			st += fmt.Sprintf("t%d,%d,%d,%s,%s,%s,%s\n", i, v.stop, j, hms(v.arr), hms(v.dep), no[v.board], no[v.alight])
		}
	}
	file := func(s string) *fstest.MapFile { return &fstest.MapFile{Data: []byte(s)} }
	return fstest.MapFS{
		"stops.txt": file(s), "trips.txt": file(tr), "stop_times.txt": file(st),
		"routes.txt": file("route_id\nr\n"),
		"calendar.txt": file("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
			"all,1,1,1,1,1,1,1,20200101,20301231\nmon,1,0,0,0,0,0,0,20200101,20301231\n"),
	}
}

// brute is a deliberately naive solver: round k gives the earliest arrival at
// every stop using at most k buses.
func brute(stops int, trips [][]visit, service []string, from, to, at, change int) (arr, buses int, ok bool) {
	const inf = 1 << 30
	ready := make([]int, stops)
	for i := range ready {
		ready[i] = inf
	}
	ready[from] = at
	arr = inf
	for k := 1; k <= 12; k++ {
		next := append([]int(nil), ready...)
		for i, t := range trips {
			for d := -1; d <= 1; d++ {
				// The query date is a Monday.
				if service[i] == "mon" && d != 0 {
					continue
				}
				for a := range t {
					if !t[a].board || ready[t[a].stop] > t[a].dep+d*day {
						continue
					}
					for _, b := range t[a+1:] {
						if !b.alight {
							continue
						}
						x := b.arr + d*day
						if b.stop == to && x < arr {
							arr, buses = x, k
						}
						if b.stop != from {
							next[b.stop] = min(next[b.stop], x+change)
						}
					}
				}
			}
		}
		ready = next
	}
	return arr, buses, arr < inf
}

func TestAgainstBruteForce(t *testing.T) {
	found := 0
	for seed := 0; seed < 4000; seed++ {
		r := rand.New(rand.NewSource(int64(seed)))
		stops := 3 + r.Intn(6)
		var trips [][]visit
		var service []string
		for i := 2 + r.Intn(10); i > 0; i-- {
			// Times in whole minutes within a narrow band, to force ties,
			// zero-duration hops and overtaking; some run past midnight.
			now := r.Intn(60) * 60
			if r.Intn(4) == 0 {
				now += day - 1800
			}
			var tr []visit
			for j := 2 + r.Intn(5); j > 0; j-- {
				v := visit{stop: r.Intn(stops), arr: now, board: r.Intn(8) > 0, alight: r.Intn(8) > 0}
				now += r.Intn(3) / 2 * 60
				v.dep = now
				now += r.Intn(8) * 60
				tr = append(tr, v)
			}
			trips = append(trips, tr)
			service = append(service, []string{"all", "all", "all", "mon"}[r.Intn(4)])
		}
		n, err := Load(feed(stops, trips, service))
		if err != nil {
			t.Fatalf("seed %d: %v", seed, err)
		}
		from, to := 0, 1+r.Intn(stops-1)
		at, change := r.Intn(40)*60, (1+r.Intn(5))*60

		wantArr, wantBuses, want := brute(stops, trips, service, from, to, at, change)
		legs, ok := n.Search(int32(from), int32(to), monday, int32(at), int32(change))
		if ok != want {
			t.Fatalf("seed %d: found=%v want %v", seed, ok, want)
		}
		if !ok {
			continue
		}
		found++
		last := legs[len(legs)-1]
		if int(last.Arr) != wantArr || len(legs) != wantBuses {
			t.Fatalf("seed %d: arrive %d on %d buses, want %d on %d", seed, last.Arr, len(legs), wantArr, wantBuses)
		}
		where, free := int32(from), int32(at)
		for _, l := range legs {
			if l.From != where || l.Dep < free || l.Arr < l.Dep {
				t.Fatalf("seed %d: broken journey %+v", seed, legs)
			}
			where, free = l.To, l.Arr+int32(change)
		}
		if where != int32(to) {
			t.Fatalf("seed %d: ends at the wrong stop", seed)
		}
		// No later departure may be just as good.
		a, b, ok := brute(stops, trips, service, from, to, int(legs[0].Dep)+1, change)
		if ok && a == wantArr && b == wantBuses {
			t.Fatalf("seed %d: could have left later than %d", seed, legs[0].Dep)
		}
	}
	if found < 500 {
		t.Fatalf("only %d journeys found; the test is too weak", found)
	}
	t.Logf("%d journeys checked", found)
}

func TestInputHandling(t *testing.T) {
	f := feed(3, [][]visit{{{0, 28800, 28800, true, true}, {1, 29400, 29400, true, true}, {2, 30000, 30000, true, true}}}, []string{"all"})
	// Blank intermediate times are interpolated and shown as estimates.
	f["stop_times.txt"].Data = []byte(strings.Replace(string(f["stop_times.txt"].Data), "8:10:00,8:10:00", ",", 1))
	f["frequencies.txt"] = &fstest.MapFile{Data: []byte("trip_id,start_time,end_time,headway_secs,exact_times\nt0,10:00,11:00,1800,1\n")}
	n, err := Load(f)
	if err != nil {
		t.Fatal(err)
	}
	var out bytes.Buffer
	if ok, err := n.Plan(&out, "stop 0", "1", "10:15", monday, 180); !ok || err != nil {
		t.Fatal(ok, err)
	}
	for _, want := range []string{"10:30  board bus r", "~10:40  get off", "after 0 change(s)"} {
		if !strings.Contains(out.String(), want) {
			t.Errorf("missing %q in:\n%s", want, out.String())
		}
	}
	if _, err := n.Find("Stop"); err == nil || !strings.Contains(err.Error(), "ids") {
		t.Errorf("partial name should list candidates, got %v", err)
	}
	if _, err := n.Find("Nowhere"); err == nil {
		t.Error("unknown stop accepted")
	}

	bad := feed(2, [][]visit{{{0, 600, 600, true, true}, {1, 300, 300, true, true}}}, []string{"all"})
	if _, err := Load(bad); err == nil || !strings.Contains(err.Error(), "backwards") {
		t.Errorf("backwards times accepted: %v", err)
	}
}
