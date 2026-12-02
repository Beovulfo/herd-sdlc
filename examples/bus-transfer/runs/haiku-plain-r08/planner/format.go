package planner

import (
	"fmt"
	"strings"
)

// Leg modes.
const (
	ModeBus  = "bus"
	ModeWalk = "walk"
)

// Journey is an earliest-arrival itinerary. Times are seconds after midnight
// of the query's service day; use FormatClock to display them.
type Journey struct {
	Depart    int32 `json:"depart"`
	Arrive    int32 `json:"arrive"`
	Transfers int   `json:"transfers"`
	Legs      []Leg `json:"legs"`
}

// Leg is a ride on one vehicle, or a walk between two stops.
type Leg struct {
	Mode     string   `json:"mode"`
	Route    string   `json:"route,omitempty"`
	Headsign string   `json:"headsign,omitempty"`
	TripID   string   `json:"trip_id,omitempty"`
	From     string   `json:"from"`
	FromID   string   `json:"from_id"`
	To       string   `json:"to"`
	ToID     string   `json:"to_id"`
	Depart   int32    `json:"depart"`
	Arrive   int32    `json:"arrive"`
	Stops    []string `json:"stops,omitempty"` // every stop of a bus leg, in order
}

// String renders the journey as a numbered list of legs.
func (j *Journey) String() string {
	var b strings.Builder
	word := "changes"
	if j.Transfers == 1 {
		word = "change"
	}
	fmt.Fprintf(&b, "Depart %s, arrive %s (%d min, %d %s)\n",
		FormatClock(j.Depart), FormatClock(j.Arrive), (j.Arrive-j.Depart)/60, j.Transfers, word)
	prevArrive := int32(-1)
	for i, l := range j.Legs {
		fmt.Fprintf(&b, "%3d. ", i+1)
		if l.Mode == ModeBus {
			name := "Bus " + l.Route
			if l.Headsign != "" {
				name += " towards " + l.Headsign
			}
			if prevArrive >= 0 {
				if wait := (l.Depart - prevArrive) / 60; wait > 0 {
					name += fmt.Sprintf(" (waits %d min)", wait)
				}
			}
			fmt.Fprintf(&b, "%s\n", name)
			hops := len(l.Stops) - 1
			unit := "stops"
			if hops == 1 {
				unit = "stop"
			}
			fmt.Fprintf(&b, "       %s %s -> %s %s (%d %s)\n",
				FormatClock(l.Depart), l.From, FormatClock(l.Arrive), l.To, hops, unit)
		} else {
			fmt.Fprintf(&b, "Walk %d min\n", (l.Arrive-l.Depart+59)/60)
			fmt.Fprintf(&b, "       %s %s -> %s %s\n",
				FormatClock(l.Depart), l.From, FormatClock(l.Arrive), l.To)
		}
		prevArrive = l.Arrive
	}
	return b.String()
}
