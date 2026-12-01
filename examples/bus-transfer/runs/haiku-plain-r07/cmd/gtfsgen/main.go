// Command gtfsgen writes a synthetic city bus network as a GTFS feed, for
// testing and benchmarking the planner at scale.
//
//	gtfsgen -dir ./big -grid 120 -routes 400 -headway 8
package main

import (
	"bufio"
	"encoding/csv"
	"flag"
	"fmt"
	"log"
	"math/rand"
	"os"
	"path/filepath"
	"strconv"
)

func main() {
	dir := flag.String("dir", "", "output directory (created if missing)")
	grid := flag.Int("grid", 100, "city is grid x grid intersections; each one is a stop")
	routes := flag.Int("routes", 300, "number of routes; each runs in both directions")
	headway := flag.Int("headway", 10, "minutes between departures on each route")
	seed := flag.Int64("seed", 1, "random seed")
	flag.Parse()
	if *dir == "" {
		log.Fatal("-dir is required")
	}
	if err := os.MkdirAll(*dir, 0o755); err != nil {
		log.Fatal(err)
	}
	rng := rand.New(rand.NewSource(*seed))
	g := *grid
	idx := func(x, y int) int { return y*g + x }
	inside := func(x, y int) bool { return x >= 0 && y >= 0 && x < g && y < g }
	steps := [][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}

	stops := [][]string{{"stop_id", "stop_name", "stop_lat", "stop_lon"}}
	for y := 0; y < g; y++ {
		for x := 0; x < g; x++ {
			stops = append(stops, []string{fmt.Sprintf("s%d", idx(x, y)), fmt.Sprintf("Street %d/%d", x, y), "0", "0"})
		}
	}
	routeRows := [][]string{{"route_id", "agency_id", "route_short_name", "route_long_name", "route_type"}}
	tripRows := [][]string{{"route_id", "service_id", "trip_id"}}
	stopTimeRows := [][]string{{"trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"}}
	nTrips := 0

	// Routes: one straight line per street row and column (so the city is
	// connected end to end), then random walks on the grid.
	var paths [][]int
	for i := 0; i < g; i++ {
		row, col := make([]int, g), make([]int, g)
		for k := 0; k < g; k++ {
			row[k], col[k] = idx(k, i), idx(i, k)
		}
		paths = append(paths, row, col)
	}
	for r := 0; r < *routes; r++ {
		// A random walk on the grid: the route visits 6 to 25 stops.
		x, y := rng.Intn(g), rng.Intn(g)
		d := steps[rng.Intn(4)]
		path := []int{idx(x, y)}
		target := 6 + rng.Intn(20)
		for len(path) < target {
			if rng.Intn(4) == 0 || !inside(x+d[0], y+d[1]) {
				d = steps[rng.Intn(4)]
				if !inside(x+d[0], y+d[1]) {
					continue
				}
			}
			x, y = x+d[0], y+d[1]
			path = append(path, idx(x, y))
		}
		paths = append(paths, path)
	}

	for r, path := range paths {
		rev := make([]int, len(path))
		for i := range path {
			rev[i] = path[len(path)-1-i]
		}

		service := "ALL"
		switch r % 3 {
		case 1:
			service = "WK"
		case 2:
			service = "WE"
		}
		routeID := fmt.Sprintf("R%d", r)
		routeRows = append(routeRows, []string{routeID, "gen", strconv.Itoa(r + 1), fmt.Sprintf("Route %d", r+1), "3"})

		for direction, seq := range [][]int{path, rev} {
			for dep := 5*3600 + 30*60; dep <= 23*3600+30*60; dep += *headway * 60 {
				tid := fmt.Sprintf("%s-%d-%d", routeID, direction, dep)
				tripRows = append(tripRows, []string{routeID, service, tid})
				nTrips++
				t := dep
				for k, s := range seq {
					if k > 0 {
						t += 60 + rng.Intn(40) // travel time to this stop
					}
					arr := t
					t += 20 // dwell
					stopTimeRows = append(stopTimeRows, []string{
						tid, clock(arr), clock(t), fmt.Sprintf("s%d", s), strconv.Itoa(k + 1),
					})
				}
			}
		}
	}

	calendar := [][]string{
		{"service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"},
		{"ALL", "1", "1", "1", "1", "1", "1", "1", "20260101", "20271231"},
		{"WK", "1", "1", "1", "1", "1", "0", "0", "20260101", "20271231"},
		{"WE", "0", "0", "0", "0", "0", "1", "1", "20260101", "20271231"},
	}
	agency := [][]string{
		{"agency_id", "agency_name", "agency_url", "agency_timezone"},
		{"gen", "Generated City", "https://example.invalid", "Europe/Amsterdam"},
	}

	files := map[string][][]string{
		"agency.txt":     agency,
		"calendar.txt":   calendar,
		"routes.txt":     routeRows,
		"stops.txt":      stops,
		"trips.txt":      tripRows,
		"stop_times.txt": stopTimeRows,
	}
	for name, rows := range files {
		if err := write(filepath.Join(*dir, name), rows); err != nil {
			log.Fatal(err)
		}
	}
	fmt.Printf("wrote %d stops, %d routes, %d trips, %d stop times to %s\n",
		len(stops)-1, len(routeRows)-1, nTrips, len(stopTimeRows)-1, *dir)
}

func clock(sec int) string {
	return fmt.Sprintf("%02d:%02d:%02d", sec/3600, sec/60%60, sec%60)
}

func write(path string, rows [][]string) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	w := csv.NewWriter(bufio.NewWriterSize(f, 1<<20))
	if err := w.WriteAll(rows); err != nil {
		return err
	}
	return w.Error()
}
