package main

import (
	"math/rand"
	"testing"
)

// brute is a deliberately naive reference: repeat "ride one more bus" over
// every run until nothing improves. It returns the earliest arrival and the
// fewest buses achieving it.
func brute(n *Network, from, to, start, change int32) (int32, int) {
	if from == to {
		return start, 0
	}
	arr := make([]int32, n.NStops)
	for i := range arr {
		arr[i] = never
	}
	arr[from] = start
	best, buses := never, 0
	for k := 1; k <= len(n.Runs)+1; k++ {
		next := append([]int32(nil), arr...)
		for _, r := range n.Runs {
			riding := false
			for _, c := range n.Trips[r.Trip].Calls {
				if riding && !c.NoAlight {
					next[c.Stop] = min(next[c.Stop], c.Arr+r.Offset)
				}
				ready := arr[c.Stop]
				if ready != never && c.Stop != from {
					ready += change
				}
				if !c.NoBoard && c.Dep+r.Offset >= ready {
					riding = true
				}
			}
		}
		arr = next
		if arr[to] < best {
			best, buses = arr[to], k
		}
	}
	return best, buses
}

func randomNetwork(rng *rand.Rand) *Network {
	nStops := 2 + rng.Intn(9)
	var trips []Trip
	var runs []Run
	for t := 0; t < 1+rng.Intn(14); t++ {
		now := int32(rng.Intn(40))
		var cs []Call
		for i := 0; i < 2+rng.Intn(7); i++ {
			// Zero-length hops, loops and overtaking all occur.
			now += int32(rng.Intn(8))
			dep := now + int32(rng.Intn(3))
			cs = append(cs, Call{int32(rng.Intn(nStops)), now, dep, rng.Intn(10) == 0, rng.Intn(10) == 0})
			now = dep
		}
		trips = append(trips, Trip{Calls: cs})
		runs = append(runs, Run{Trip: int32(t)})
	}
	return NewNetwork(nStops, trips, runs)
}

func TestAgainstBruteForce(t *testing.T) {
	rng := rand.New(rand.NewSource(1))
	for i := 0; i < 100000; i++ {
		n := randomNetwork(rng)
		from, to := int32(rng.Intn(n.NStops)), int32(rng.Intn(n.NStops))
		start, change := int32(rng.Intn(40)), int32(rng.Intn(5))
		want, buses := brute(n, from, to, start, change)
		legs, got, ok := n.Plan([]int32{from}, []int32{to}, start, change)
		if ok != (want != never) || ok && (got != want || len(legs) != buses) {
			t.Fatalf("case %d: got %v %d with %d buses, want %d with %d", i, ok, got, len(legs), want, buses)
		}
		// The journey itself must be rideable.
		at, now := from, start
		for j, l := range legs {
			r := n.Runs[l.Run]
			b, a := n.Trips[r.Trip].Calls[l.Board], n.Trips[r.Trip].Calls[l.Alight]
			if j > 0 {
				now += change
			}
			if b.Stop != at || b.Dep < now || l.Alight <= l.Board || b.NoBoard || a.NoAlight {
				t.Fatalf("case %d: leg %d cannot be ridden", i, j)
			}
			at, now = a.Stop, a.Arr
		}
		if ok && (at != to || now != got) {
			t.Fatalf("case %d: journey ends at stop %d time %d", i, at, now)
		}
	}
}
