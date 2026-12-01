// Command journey prints the earliest-arrival bus journey between two stops of
// a GTFS timetable.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"time"

	"journeyplanner/planner"
)

func main() {
	gtfs := flag.String("gtfs", "", "GTFS feed directory (stops.txt, routes.txt, trips.txt, stop_times.txt, calendar*.txt, frequencies.txt)")
	from := flag.String("from", "", "departure stop: a stop_id, or an exact stop name")
	to := flag.String("to", "", "destination stop: a stop_id, or an exact stop name")
	depart := flag.String("depart", "", "earliest departure time, HH:MM or HH:MM:SS")
	date := flag.String("date", "", "travel date, YYYY-MM-DD (default: today)")
	minChange := flag.Int("min-change", 3, "minimum minutes between getting off one bus and boarding the next")
	maxWalk := flag.Float64("max-walk", planner.DefaultMaxWalkM, "maximum walking distance in metres between stops for a transfer (negative disables walking)")
	asJSON := flag.Bool("json", false, "print the journey as JSON")
	flag.Parse()

	if *gtfs == "" || *from == "" || *to == "" || *depart == "" {
		flag.Usage()
		os.Exit(2)
	}
	if *date == "" {
		*date = time.Now().Format("2006-01-02")
	}
	day, err := planner.ParseDate(*date)
	check(err)
	dep, err := planner.ParseClock(*depart)
	check(err)

	net, rep, err := planner.Load(*gtfs, planner.Options{MaxWalkM: *maxWalk})
	check(err)
	fmt.Fprintf(os.Stderr, "loaded %d stops, %d trips, %d connections (feed %s to %s) in %s; skipped %d trips, %d rows\n",
		rep.Stops, rep.Trips, rep.Connections, rep.FeedFrom, rep.FeedTo, rep.Elapsed.Round(time.Millisecond),
		rep.SkippedTrips, rep.SkippedRows)

	j, err := net.Plan(planner.Query{
		From:      *from,
		To:        *to,
		Day:       day,
		Depart:    dep,
		MinChange: int32(*minChange * 60),
	})
	if err != nil {
		var nj *planner.NoJourneyError
		if errors.As(err, &nj) {
			fmt.Println(nj.Reason)
			os.Exit(3)
		}
		check(err)
	}
	if *asJSON {
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		check(enc.Encode(j))
		return
	}
	fmt.Print(j.String())
}

func check(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
}
