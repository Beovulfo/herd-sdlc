package busplan

import (
	"fmt"
	"strings"
)

// Journey is an itinerary: a sequence of bus rides and walking transfers.
type Journey struct {
	From       string `json:"from"` // origin as the user typed it
	To         string `json:"to"`   // destination as the user typed it
	Date       string `json:"date"`
	DepartTime string `json:"depart"`
	ArriveTime string `json:"arrive"`
	Legs       []Leg  `json:"legs"`

	depart, arrive int32
}

// Leg is one ride on a bus, or one walk between stops.
type Leg struct {
	Mode       string `json:"mode"` // "bus" or "walk"
	Route      string `json:"route,omitempty"`
	Headsign   string `json:"headsign,omitempty"`
	TripID     string `json:"trip_id,omitempty"`
	From       string `json:"from"`
	To         string `json:"to"`
	DepartTime string `json:"depart"`
	ArriveTime string `json:"arrive"`
	Stops      int    `json:"stops,omitempty"` // number of stop-to-stop hops on a bus

	depart, arrive int32
}

// journey turns the label chain ending at lab into a Journey.
func (n *Network) journey(s *search, lab int32, date int, t0 int32) *Journey {
	var chain []int32 // labels from the destination back to the origin
	for l := lab; l >= 0 && s.labels[l].kind != labelStart; l = s.labels[l].prev {
		chain = append(chain, l)
	}

	j := &Journey{Date: formatDate(date), Legs: make([]Leg, 0, len(chain))}
	for i := len(chain) - 1; i >= 0; i-- {
		lb := s.labels[chain[i]]
		switch lb.kind {
		case labelWalk:
			prev := s.labels[lb.prev]
			j.Legs = append(j.Legs, n.leg("walk", prev.stop, lb.stop, prev.at, lb.at))
		case labelRide:
			bc := s.day.conns[lb.board]
			ac := s.day.conns[lb.conn]
			inst := s.day.insts[bc.inst]
			trip := n.f.trips[inst.trip]
			leg := n.leg("bus", bc.from, ac.to, bc.dep, ac.arr)
			leg.Route = n.f.routeName(trip.routeID)
			leg.Headsign = trip.headsign
			leg.TripID = trip.id
			leg.Stops = int(ac.pos + 1 - bc.pos)
			j.Legs = append(j.Legs, leg)
		}
	}

	j.depart = t0
	if len(j.Legs) > 0 {
		j.depart = j.Legs[0].depart
	}
	j.arrive = s.labels[lab].at
	j.DepartTime = formatClock(j.depart)
	j.ArriveTime = formatClock(j.arrive)
	return j
}

func (n *Network) leg(mode string, from, to int32, dep, arr int32) Leg {
	return Leg{
		Mode:       mode,
		From:       n.f.stopNames[from],
		To:         n.f.stopNames[to],
		DepartTime: formatClock(dep),
		ArriveTime: formatClock(arr),
		depart:     dep,
		arrive:     arr,
	}
}

// Format renders the journey as numbered steps, with the wait at each change.
func (j *Journey) Format() string {
	var b strings.Builder
	fmt.Fprintf(&b, "%s on %s: leave %s at %s, arrive %s at %s (%d min)\n",
		j.From, j.Date, j.From, j.DepartTime, j.To, j.ArriveTime, minutes(j.arrive-j.depart))
	if len(j.Legs) == 0 {
		b.WriteString("  You are already at the destination.\n")
		return b.String()
	}
	buses := 0
	for i, l := range j.Legs {
		if i > 0 {
			wait := l.depart - j.Legs[i-1].arrive
			fmt.Fprintf(&b, "     change at %s, wait %d min\n", j.Legs[i-1].To, minutes(wait))
		}
		if l.Mode == "bus" {
			buses++
			fmt.Fprintf(&b, "  %d. Bus %s toward %s: %s %s -> %s %s (%d stop(s))\n",
				i+1, l.Route, l.Headsign, l.From, l.DepartTime, l.To, l.ArriveTime, l.Stops)
		} else {
			fmt.Fprintf(&b, "  %d. Walk %s -> %s (%d min)\n",
				i+1, l.From, l.To, minutes(l.arrive-l.depart))
		}
	}
	changes := buses - 1
	if changes < 0 {
		changes = 0
	}
	fmt.Fprintf(&b, "%d bus ride(s), %d change(s)\n", buses, changes)
	return b.String()
}

// minutes rounds seconds to whole minutes.
func minutes(sec int32) int32 {
	return (sec + 30) / 60
}
