package busplanner

import (
	"errors"
	"fmt"
	"math"
	"slices"
	"time"
)

// DefaultMinChange is the time allowed to get off one bus and onto another.
const DefaultMinChange = 3 * time.Minute

// DefaultMaxJourney is how long after departure a journey may end.
const DefaultMaxJourney = 24 * time.Hour

// Visit is a stop on a ride, with the times at which the bus is there.
type Visit struct {
	Stop     int32
	Arr, Dep int64 // planner time (see ParseDeparture)
}

// Ride is one bus, from its boarding stop to its alighting stop.
type Ride struct {
	Route  string
	TripID string
	Trip   int32
	Visits []Visit // boarding stop first, alighting stop last
}

// Change is a point where the traveller gets off one bus and boards the next.
type Change struct {
	Stop           int32
	Arrive, Depart int64
}

// Journey is an earliest-arrival itinerary.
type Journey struct {
	Depart, Arrive int64
	Rides          []Ride
	Changes        []Change
}

// NoJourneyError says that no journey exists, and why.
type NoJourneyError struct{ Reason string }

func (e *NoJourneyError) Error() string { return e.Reason }

// leg is an immutable record of one bus ride. prev is the leg that brought the
// traveller to the boarding stop, or -1 if the journey starts there.
type leg struct {
	trip                  int32
	prev                  int32
	day                   int64
	boardStop, alightStop int32
	boardSeq, alightSeq   int32
	dep, arr              int64
}

// tripState records the first boarding of one bus run (a trip on one service day).
type tripState struct {
	gen       uint32
	prev      int32
	day       int64
	boardStop int32
	boardSeq  int32
	dep       int64
}

type cursor struct {
	day int64
	i   int
}

// Planner answers earliest-arrival queries with the Connection Scan Algorithm
// (Dibbelt, Pajor, Strasser, Wagner 2013). It scans the connections in time
// order from the departure time, so a query costs time proportional to the
// buses that leave between departure and arrival, not to the size of the
// network. The result is exact for the given minimum change time.
//
// A Planner keeps scratch memory between queries and is not safe for
// concurrent use; create one per goroutine. The Timetable may be shared.
type Planner struct {
	tt        *Timetable
	minChange int64 // seconds
	maxSpan   int64 // seconds

	gen      uint32
	isTarget []bool
	arrT     []int64 // earliest arrival per stop
	boardT   []int64 // earliest time a new bus can be boarded per stop
	boardLeg []int32
	trips    []tripState
	cursors  []cursor
	legs     []leg
}

// NewPlanner creates a planner. minChange is the minimum time between getting
// off one bus and boarding another; maxJourney bounds the search window.
func NewPlanner(tt *Timetable, minChange, maxJourney time.Duration) *Planner {
	mc := int64(minChange / time.Second)
	if mc < 0 {
		mc = 0
	}
	return &Planner{tt: tt, minChange: mc, maxSpan: int64(maxJourney / time.Second)}
}

// Plan finds the journey that reaches any of targets earliest, departing from
// any of sources no earlier than depart (see ParseDeparture for the time
// format). The journey must arrive within maxJourney of depart. It returns
// *NoJourneyError when no such journey exists.
func (p *Planner) Plan(sources, targets []int32, depart int64) (*Journey, error) {
	tt := p.tt
	if len(sources) == 0 || len(targets) == 0 {
		return nil, errors.New("no start or destination stops")
	}
	p.reset()
	defer func() {
		for _, t := range targets {
			p.isTarget[t] = false
		}
	}()
	for _, t := range targets {
		p.isTarget[t] = true
	}
	for _, s := range sources {
		if p.isTarget[s] {
			return nil, errors.New("start and destination are the same stop")
		}
	}
	for _, s := range sources {
		p.arrT[s] = depart
		p.boardT[s] = depart
		p.boardLeg[s] = -1
	}

	// Service days that can contribute: a trip running on day d departs at
	// d*86400 + time-of-day, so days from one before the departure day up to
	// the day the search window ends.
	deadline := depart + p.maxSpan
	first := floorDiv(depart, daySeconds) - 1
	last := floorDiv(deadline, daySeconds)
	p.cursors = p.cursors[:0]
	for day := first; day <= last; day++ {
		p.cursors = append(p.cursors, cursor{day: day, i: lowerBoundDep(tt.conns, depart-day*daySeconds)})
	}
	nc := len(p.cursors)
	need := len(tt.Trips) * nc
	if cap(p.trips) < need {
		p.trips = make([]tripState, need)
	} else {
		p.trips = p.trips[:need]
	}
	p.legs = p.legs[:0]

	conns := tt.conns
	bestArr := int64(math.MaxInt64)
	bestLeg := int32(-1)
	for {
		// Take the earliest next connection over all service days.
		bi := -1
		bt := int64(math.MaxInt64)
		for ci := range p.cursors {
			c := &p.cursors[ci]
			if c.i < len(conns) {
				if t := c.day*daySeconds + int64(conns[c.i].Dep); t < bt {
					bt, bi = t, ci
				}
			}
		}
		if bi < 0 || bt > deadline || bt >= bestArr {
			break
		}
		c := &p.cursors[bi]
		cn := conns[c.i]
		c.i++
		if !tt.runsOn(cn.Trip, c.day) {
			continue
		}

		st := &p.trips[int(cn.Trip)*nc+bi]
		if st.gen != p.gen {
			// Not on this bus yet: board only if we can make it to this stop in time.
			if bt < p.boardT[cn.From] {
				continue
			}
			*st = tripState{gen: p.gen, prev: p.boardLeg[cn.From], day: c.day, boardStop: cn.From, boardSeq: cn.Seq, dep: bt}
		}

		arr := c.day*daySeconds + int64(cn.Arr)
		if arr <= deadline && arr < p.arrT[cn.To] {
			p.legs = append(p.legs, leg{
				trip:       cn.Trip,
				prev:       st.prev,
				day:        st.day,
				boardStop:  st.boardStop,
				alightStop: cn.To,
				boardSeq:   st.boardSeq,
				alightSeq:  cn.Seq + 1,
				dep:        st.dep,
				arr:        arr,
			})
			li := int32(len(p.legs) - 1)
			p.arrT[cn.To] = arr
			if ta := arr + p.minChange; ta < p.boardT[cn.To] {
				p.boardT[cn.To] = ta
				p.boardLeg[cn.To] = li
			}
			if p.isTarget[cn.To] && arr < bestArr {
				bestArr, bestLeg = arr, li
			}
		}
	}

	if bestLeg < 0 {
		return nil, p.explain(sources, targets, depart)
	}
	return p.journey(bestLeg), nil
}

func (p *Planner) reset() {
	n := len(p.tt.Stops)
	if len(p.arrT) != n {
		p.arrT = make([]int64, n)
		p.boardT = make([]int64, n)
		p.boardLeg = make([]int32, n)
		p.isTarget = make([]bool, n)
	}
	for i := range p.arrT {
		p.arrT[i] = math.MaxInt64
		p.boardT[i] = math.MaxInt64
	}
	p.gen++
	if p.gen == 0 { // wrapped: invalidate all stamps
		clear(p.trips)
		p.gen = 1
	}
}

func (p *Planner) journey(last int32) *Journey {
	tt := p.tt
	var chain []leg
	for l := last; l >= 0; l = p.legs[l].prev {
		chain = append(chain, p.legs[l])
	}
	slices.Reverse(chain)

	j := &Journey{Depart: chain[0].dep, Arrive: chain[len(chain)-1].arr}
	for k, lg := range chain {
		trip := &tt.Trips[lg.trip]
		r := Ride{Route: tt.Routes[trip.Route], TripID: trip.ID, Trip: lg.trip}
		for pos := lg.boardSeq; pos <= lg.alightSeq; pos++ {
			r.Visits = append(r.Visits, Visit{
				Stop: trip.Stops[pos],
				Arr:  lg.day*daySeconds + int64(trip.Arr[pos]),
				Dep:  lg.day*daySeconds + int64(trip.Dep[pos]),
			})
		}
		r.Visits[0].Arr = lg.dep
		j.Rides = append(j.Rides, r)
		if k > 0 {
			j.Changes = append(j.Changes, Change{Stop: lg.boardStop, Arrive: chain[k-1].arr, Depart: lg.dep})
		}
	}
	return j
}

// explain works out why no journey was found, for the error message.
func (p *Planner) explain(sources, targets []int32, depart int64) error {
	tt := p.tt
	from := tt.Stops[sources[0]].Name
	to := tt.Stops[targets[0]].Name
	connected := false
	for _, s := range sources {
		for _, t := range targets {
			if tt.comp[s] == tt.comp[t] {
				connected = true
			}
		}
	}
	if !connected {
		return &NoJourneyError{Reason: fmt.Sprintf(
			"no bus route connects %q and %q: they are in separate parts of the network, so no journey exists on any date", from, to)}
	}
	const horizon = 14
	next, ok := tt.nextDeparture(sources, depart, horizon)
	if !ok {
		return &NoJourneyError{Reason: fmt.Sprintf(
			"no bus leaves %q on or after %s in the next %d days", from, FormatTime(depart), horizon)}
	}
	return &NoJourneyError{Reason: fmt.Sprintf(
		"no sequence of buses gets from %q to %q within %s of departing at %s, allowing %s to change buses; the next bus from %q leaves at %s",
		from, to, time.Duration(p.maxSpan)*time.Second, FormatTime(depart),
		time.Duration(p.minChange)*time.Second, from, FormatTime(next))}
}
