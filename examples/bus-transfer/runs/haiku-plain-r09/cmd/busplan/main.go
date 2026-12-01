// Command busplan finds the earliest-arriving bus journey between two stops
// of a GTFS feed.
//
// Exit codes: 0 journey found, 1 no journey possible, 2 bad input or feed.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"time"

	"busplan"
)

func main() {
	gtfs := flag.String("gtfs", "", "GTFS feed: a directory or a .zip file (required)")
	from := flag.String("from", "", "origin: stop name or stop_id (required)")
	to := flag.String("to", "", "destination: stop name or stop_id (required)")
	date := flag.String("date", "", "service date, YYYY-MM-DD (default: today)")
	depart := flag.String("depart", "", "leave no earlier than HH:MM (default: now). Hours above 23 are allowed, e.g. 24:30")
	transfer := flag.Duration("transfer", 3*time.Minute, "minimum time needed to change buses")
	asJSON := flag.Bool("json", false, "print the journey as JSON")
	flag.Parse()

	if *gtfs == "" || *from == "" || *to == "" {
		flag.Usage()
		os.Exit(2)
	}

	loadStart := time.Now()
	net, err := busplan.Load(*gtfs)
	if err != nil {
		fmt.Fprintln(os.Stderr, "error loading feed:", err)
		os.Exit(2)
	}
	loadTime := time.Since(loadStart)

	queryStart := time.Now()
	j, err := net.Plan(busplan.Query{
		From:     *from,
		To:       *to,
		Date:     *date,
		Depart:   *depart,
		Transfer: *transfer,
	})
	queryTime := time.Since(queryStart)

	var noJourney *busplan.NoJourneyError
	if errors.As(err, &noJourney) {
		fmt.Println("No journey possible:", noJourney.Message)
		fmt.Fprintf(os.Stderr, "(feed loaded in %v, searched in %v)\n", loadTime.Round(time.Millisecond), queryTime.Round(time.Microsecond))
		os.Exit(1)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(2)
	}

	if *asJSON {
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		if err := enc.Encode(j); err != nil {
			fmt.Fprintln(os.Stderr, "error:", err)
			os.Exit(2)
		}
	} else {
		fmt.Print(j.Format())
	}
	fmt.Fprintf(os.Stderr, "(feed loaded in %v, searched in %v)\n", loadTime.Round(time.Millisecond), queryTime.Round(time.Microsecond))
}
