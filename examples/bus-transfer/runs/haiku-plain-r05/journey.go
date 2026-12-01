package busplan

import (
	"fmt"
	"time"
)

// Leg is one step of a journey: a ride on a vehicle, or a walk between stops.
// Times are seconds after midnight of the journey's Date.
type Leg struct {
	Walk     bool
	Route    string
	Trip     string
	Headsign string
	FromStop string
	FromID   string
	ToStop   string
	ToID     string
	Dep      int
	Arr      int
	// Wait is, for rides, the time spent at FromStop before boarding.
	Wait int
}

// Journey is the earliest-arrival itinerary for a query.
type Journey struct {
	Date      time.Time
	Depart    int // the requested earliest departure
	Arrive    int
	Legs      []Leg
	Transfers int // changes between vehicles
}

// FormatClock renders seconds after midnight as HH:MM, adding "(+Nd)" past midnight.
func FormatClock(sec int) string {
	s := sec % secondsPerDay
	out := fmt.Sprintf("%02d:%02d", s/3600, s%3600/60)
	if sec >= secondsPerDay {
		out += fmt.Sprintf(" (+%dd)", sec/secondsPerDay)
	}
	return out
}
