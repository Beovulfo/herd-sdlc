package planner

import (
	"fmt"
	"strings"
)

// Leg is one part of a journey: a ride on a bus, or a walk between two stops.
type Leg struct {
	Mode         string // "bus" or "walk"
	From, To     string // stop names
	FromID, ToID string
	Route        string // bus only
	Trip         string // bus only: trip_id from the feed
	Headsign     string // bus only
	ServiceDate  Day    // bus only: the service day the bus runs on
	Depart       int32  // seconds after midnight of the query date (may exceed 86400)
	Arrive       int32
}

// Result is the outcome of an earliest-arrival query.
type Result struct {
	Found    bool
	Reason   string // why no journey exists (when !Found)
	From, To string
	Date     Day
	Depart   int32 // requested departure time
	Arrive   int32 // arrival time at the destination
	Changes  int   // number of bus-to-bus changes
	Legs     []Leg
}

// Format renders the result as readable text.
func (r Result) Format() string {
	var b strings.Builder
	if !r.Found {
		b.WriteString(r.Reason + "\n")
		return b.String()
	}
	fmt.Fprintf(&b, "From %q to %q, %s, asked to leave at %s\n", r.From, r.To, DayString(r.Date), Clock(r.Depart))
	if len(r.Legs) == 0 {
		fmt.Fprintf(&b, "Origin and destination are the same stop.\n")
		return b.String()
	}
	seenBus := false
	for i, l := range r.Legs {
		if l.Mode == "bus" {
			seenBus = true
			fmt.Fprintf(&b, "  %d. Bus %s%s: %q %s -> %q %s\n", i+1, l.Route, headsignText(l.Headsign),
				l.From, Clock(l.Depart), l.To, Clock(l.Arrive))
		} else {
			fmt.Fprintf(&b, "  %d. Walk: %q %s -> %q %s\n", i+1, l.From, Clock(l.Depart), l.To, Clock(l.Arrive))
		}
		if i+1 < len(r.Legs) && r.Legs[i+1].Mode == "bus" && seenBus {
			wait := r.Legs[i+1].Depart - l.Arrive
			fmt.Fprintf(&b, "     change at %q: %d min\n", l.To, wait/60)
		}
	}
	trip := r.Arrive - r.Legs[0].Depart
	fmt.Fprintf(&b, "Arrive %s (%d min journey, %d change(s))\n", Clock(r.Arrive), trip/60, r.Changes)
	return b.String()
}

func headsignText(h string) string {
	if h == "" {
		return ""
	}
	return fmt.Sprintf(" to %q", h)
}
