package main

import (
	"fmt"
	"math/rand"
	"strings"
	"testing"
	"time"
)

// TestLargeNetwork builds a grid city (bus line along every row and column, both
// directions) and times loading and querying. Run with: go test -run Large -v
func TestLargeNetwork(t *testing.T) {
	if testing.Short() {
		t.Skip()
	}
	const side = 150 // 22,500 stops
	var s, rt, tr, st strings.Builder
	s.WriteString("stop_id\n")
	for i := 0; i < side*side; i++ {
		fmt.Fprintf(&s, "%d\n", i)
	}
	rt.WriteString("route_id\n")
	tr.WriteString("route_id,service_id,trip_id\n")
	st.WriteString("trip_id,stop_id,stop_sequence,arrival_time,departure_time\n")
	trip := 0
	for line := 0; line < 4*side; line++ {
		fmt.Fprintf(&rt, "r%d\n", line)
		for start := 5 * 60; start < 23*60; start += 15 {
			fmt.Fprintf(&tr, "r%d,s,%d\n", line, trip)
			for i := 0; i < side; i++ {
				k := i
				if line%2 == 1 {
					k = side - 1 - i
				}
				stop := (line/4)*side + k
				if line%4 >= 2 {
					stop = k*side + line/4
				}
				fmt.Fprintf(&st, "%d,%d,%d,%s,%s\n", trip, stop, i, hm(start+line%7+i), hm(start+line%7+i))
			}
			trip++
		}
	}
	f := feed(map[string]string{"stops.txt": s.String(), "routes.txt": rt.String(), "trips.txt": tr.String(), "stop_times.txt": st.String()})
	began := time.Now()
	n, err := load(f, 180)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("%d stops, %d trips, %d stop times: loaded in %v", len(n.Stops), n.Trips, n.Trips*side, time.Since(began))
	r := rand.New(rand.NewSource(1))
	var total, worst time.Duration
	const queries = 200
	for q := 0; q < queries; q++ {
		a, b := int32(r.Intn(side*side)), int32(r.Intn(side*side))
		began = time.Now()
		j := n.Plan([]int32{a}, []int32{b}, date, int32(6*3600+r.Intn(10*3600)), 2)
		d := time.Since(began)
		total += d
		worst = max(worst, d)
		if j == nil {
			t.Fatal("no journey in a connected grid")
		}
	}
	t.Logf("query average %v, worst %v", total/queries, worst)
}
