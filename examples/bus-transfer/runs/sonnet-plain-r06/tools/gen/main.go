// Command gen writes a large synthetic city as a GTFS folder, for timing.
// Stops form a square grid; routes run along rows and columns both ways.
package main

import (
	"bufio"
	"flag"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
)

func main() {
	side := flag.Int("side", 200, "grid side; stops = side*side")
	headway := flag.Int("headway", 10, "minutes between buses")
	out := flag.String("out", "", "output folder (required)")
	flag.Parse()
	if *out == "" || *side < 2 || *headway < 1 {
		flag.Usage()
		os.Exit(2)
	}
	check(os.MkdirAll(*out, 0o755))
	if old, err := os.ReadDir(*out); err != nil || len(old) > 0 {
		check(fmt.Errorf("%s is not an empty folder; refusing to write into it", *out))
	}
	file := func(name, header string) (*bufio.Writer, func()) {
		f, err := os.Create(filepath.Join(*out, name))
		check(err)
		w := bufio.NewWriter(f)
		fmt.Fprintln(w, header)
		return w, func() { check(w.Flush()); check(f.Close()) }
	}
	stops, c1 := file("stops.txt", "stop_id,stop_name")
	for y := 0; y < *side; y++ {
		for x := 0; x < *side; x++ {
			fmt.Fprintf(stops, "%d_%d,Stop %d %d\n", x, y, x, y)
		}
	}
	c1()
	routes, c2 := file("routes.txt", "route_id,route_short_name")
	trips, c3 := file("trips.txt", "route_id,service_id,trip_id")
	times, c4 := file("stop_times.txt", "trip_id,arrival_time,departure_time,stop_id,stop_sequence")
	rng := rand.New(rand.NewSource(1))
	total, id := 0, 0
	for line := 0; line < *side; line++ {
		for dir := 0; dir < 4; dir++ {
			route := fmt.Sprintf("r%d_%d", line, dir)
			fmt.Fprintf(routes, "%s,%s\n", route, route)
			for start := 5*60 + rng.Intn(*headway); start < 24*60; start += *headway {
				id++
				fmt.Fprintf(trips, "%s,d,t%d\n", route, id)
				t := start * 60
				for i := 0; i < *side; i++ {
					k := i
					if dir%2 == 1 {
						k = *side - 1 - i
					}
					x, y := k, line
					if dir >= 2 {
						x, y = line, k
					}
					hm := fmt.Sprintf("%02d:%02d:%02d", t/3600, t/60%60, t%60)
					fmt.Fprintf(times, "t%d,%s,%s,%d_%d,%d\n", id, hm, hm, x, y, i)
					t += 60 + rng.Intn(60) // uneven, so some buses overtake
					total++
				}
			}
		}
	}
	c2()
	c3()
	c4()
	fmt.Printf("%d stops, %d trips, %d stop times\n", *side**side, id, total)
}

func check(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
