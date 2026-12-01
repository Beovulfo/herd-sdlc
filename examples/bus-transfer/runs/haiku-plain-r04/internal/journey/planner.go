package journey

import (
	"fmt"
	"math"
	"sort"
	"time"
)

const inf = int32(math.MaxInt32)

// Code classifies why no journey was found.
type Code int

const (
	CodeSameStop          Code = iota + 1 // start and destination are the same stop
	CodeNotConnected                      // no sequence of trips links the stops, ignoring timetables
	CodeNoServiceOnDate                   // no service runs on the date
	CodeNoDeparturesAfter                 // no bus leaves the start after the requested time that day
	CodeNoJourney                         // buses link the stops, but none that day fits the time and transfer rules
)

// Error is returned by Plan when there is no journey. Message is for people.
type Error struct {
	Code    Code
	Message string
}

func (e *Error) Error() string { return e.Message }

// Request asks for the earliest arrival from any origin stop to any destination stop.
type Request struct {
	Origins, Destinations []int32 // stop indexes, from Timetable.FindStops
	FromName, ToName      string  // as the user typed them, used in messages
	Date                  int     // service date, yyyymmdd
	Depart                int32   // earliest departure, seconds after midnight
	MinTransfer           int32   // seconds needed between getting off one bus and boarding another
}

// Leg is one ride on one vehicle.
type Leg struct {
	TripID   string
	Route    string
	Headsign string
	From, To string // stop names
	Dep, Arr int32  // seconds after service-day midnight
	Stops    int    // stops travelled after boarding, including the one alighted at
}

// Journey is a complete earliest-arrival journey.
type Journey struct {
	Departure, Arrival int32
	Legs               []Leg
}

// Changes is the number of times the traveller switches vehicle.
func (j *Journey) Changes() int { return len(j.Legs) - 1 }

// event identifies a boarding or alighting connection, with its day offset.
type event struct {
	conn int32 // connection index; -1 for the journey's origin
	day  int8  // 0: the service day; 1: the previous service day (times shifted by -86400)
}

// Planner answers queries on a Timetable. It keeps scratch memory between
// queries, so reuse one Planner per goroutine. A Planner is not safe for
// concurrent use.
type Planner struct {
	tt *Timetable

	gen       uint32 // query stamp for the trip arrays, so they need no clearing
	buffer    int32
	bestArr   int32
	bestEv    event
	avail     []int32 // per stop: earliest time a passenger can board there
	availFrom []event // per stop: the alighting that made avail possible
	target    []bool
	tripGen   [2][]uint32 // per trip and day: equals gen when the trip has been boarded
	boardConn [2][]int32  // per trip and day: connection where it was boarded
	boardPrev [2][]event  // per trip and day: alighting that preceded the boarding
}

// NewPlanner allocates the scratch memory for queries on tt.
func NewPlanner(tt *Timetable) *Planner {
	n, m := len(tt.StopNames), len(tt.Trips)
	p := &Planner{
		tt:        tt,
		avail:     make([]int32, n),
		availFrom: make([]event, n),
		target:    make([]bool, n),
	}
	for d := 0; d < 2; d++ {
		p.tripGen[d] = make([]uint32, m)
		p.boardConn[d] = make([]int32, m)
		p.boardPrev[d] = make([]event, m)
	}
	return p
}

// Plan returns the journey that arrives earliest, or an *Error explaining why none exists.
//
// It is the Connection Scan Algorithm with a minimum change time. A stop
// becomes usable for boarding MinTransfer seconds after a passenger arrives
// there by bus. The origin is usable from Depart, with no wait. Staying on a
// vehicle never needs a change. The scan stops once no remaining connection
// can arrive earlier than the best arrival found.
func (p *Planner) Plan(req Request) (*Journey, error) {
	tt := p.tt
	if len(req.Origins) == 0 || len(req.Destinations) == 0 {
		return nil, fmt.Errorf("no origin or destination stop given")
	}
	for i := range p.avail {
		p.avail[i] = inf
		p.target[i] = false
	}
	p.gen++
	if p.gen == 0 { // counter wrapped: clear the stamps once
		for d := range p.tripGen {
			clear(p.tripGen[d])
		}
		p.gen = 1
	}
	p.buffer = req.MinTransfer
	p.bestArr = inf
	for _, s := range req.Destinations {
		p.target[s] = true
	}
	for _, s := range req.Origins {
		if p.target[s] {
			return nil, &Error{Code: CodeSameStop, Message: "the start and the destination are the same stop"}
		}
		p.avail[s] = req.Depart
		p.availFrom[s] = event{conn: -1}
	}

	act := tt.activeDays(req.Date)
	conns := tt.Conns
	// Two cursors merge the connections of the service day (raw time >= Depart)
	// with those of the previous service day (raw time >= Depart+86400).
	i0 := lowerBound(conns, req.Depart)
	i1 := lowerBound(conns, req.Depart+daySecs)
	for {
		for i0 < len(conns) && !act[0][conns[i0].Service] {
			i0++
		}
		for i1 < len(conns) && !act[1][conns[i1].Service] {
			i1++
		}
		var ci int
		var d int8
		var dep int32
		if i0 < len(conns) && (i1 >= len(conns) || conns[i0].Dep <= conns[i1].Dep-daySecs) {
			ci, d, dep = i0, 0, conns[i0].Dep
			i0++
		} else if i1 < len(conns) {
			ci, d, dep = i1, 1, conns[i1].Dep-daySecs
			i1++
		} else {
			break
		}
		if dep >= p.bestArr {
			break
		}
		p.relax(ci, d, dep)
	}

	if p.bestArr == inf {
		return nil, p.diagnose(req, act)
	}
	return p.extract(), nil
}

// relax processes one connection, which departs at dep (on the query's timeline).
func (p *Planner) relax(ci int, d int8, dep int32) {
	c := &p.tt.Conns[ci]
	arr := c.Arr
	if d == 1 {
		arr -= daySecs
	}
	trips := p.tripGen[d]
	if trips[c.Trip] != p.gen {
		// Not on board yet: board here only if a passenger can be here in time.
		if !c.BoardOK || p.avail[c.From] > dep {
			return
		}
		trips[c.Trip] = p.gen
		p.boardConn[d][c.Trip] = int32(ci)
		p.boardPrev[d][c.Trip] = p.availFrom[c.From]
	}
	if !c.AlightOK {
		return
	}
	if p.target[c.To] && arr < p.bestArr {
		p.bestArr = arr
		p.bestEv = event{conn: int32(ci), day: d}
	}
	if ready := arr + p.buffer; ready < p.avail[c.To] {
		p.avail[c.To] = ready
		p.availFrom[c.To] = event{conn: int32(ci), day: d}
	}
}

// extract rebuilds the journey that ends with the best arrival, by following
// the boarding records backwards from the destination.
func (p *Planner) extract() *Journey {
	tt := p.tt
	var legs []Leg
	ev := p.bestEv
	for {
		c := &tt.Conns[ev.conn]
		b := &tt.Conns[p.boardConn[ev.day][c.Trip]]
		shift := int32(0)
		if ev.day == 1 {
			shift = -daySecs
		}
		info := tt.Trips[c.Trip]
		legs = append(legs, Leg{
			TripID:   info.ID,
			Route:    info.Route,
			Headsign: info.Headsign,
			From:     tt.StopNames[b.From],
			To:       tt.StopNames[c.To],
			Dep:      b.Dep + shift,
			Arr:      c.Arr + shift,
			Stops:    int(c.Seq - b.Seq + 1),
		})
		prev := p.boardPrev[ev.day][c.Trip]
		if prev.conn < 0 {
			break
		}
		ev = prev
	}
	for i, j := 0, len(legs)-1; i < j; i, j = i+1, j-1 {
		legs[i], legs[j] = legs[j], legs[i]
	}
	return &Journey{Departure: legs[0].Dep, Arrival: legs[len(legs)-1].Arr, Legs: legs}
}

// diagnose explains, from the most basic cause, why no journey was found.
func (p *Planner) diagnose(req Request, act [2][]bool) error {
	tt := p.tt
	date := fmt.Sprintf("%04d-%02d-%02d", req.Date/10000, (req.Date/100)%100, req.Date%100)
	from, to := req.FromName, req.ToName
	if from == "" {
		from = tt.StopNames[req.Origins[0]]
	}
	if to == "" {
		to = tt.StopNames[req.Destinations[0]]
	}
	if !p.reachable(req.Origins, req.Destinations) {
		return &Error{Code: CodeNotConnected, Message: fmt.Sprintf(
			"no journey: no bus route connects %q with %q, even ignoring timetables", from, to)}
	}
	if !anyTrue(act[0]) && !anyTrue(act[1]) {
		return &Error{Code: CodeNoServiceOnDate, Message: fmt.Sprintf(
			"no journey: no buses run on %s", date)}
	}
	if !p.departuresAfter(req, act) {
		return &Error{Code: CodeNoDeparturesAfter, Message: fmt.Sprintf(
			"no journey: no buses leave %q at or after %s on %s", from, FormatTime(req.Depart), date)}
	}
	return &Error{Code: CodeNoJourney, Message: fmt.Sprintf(
		"no journey: buses on %s link %q with %q, but no trip leaving %q at or after %s "+
			"reaches %q keeping %s between buses", date, from, to, from, FormatTime(req.Depart), to, minutesText(req.MinTransfer))}
}

// reachable reports whether any destination can be reached from the origins
// by trips, ignoring times, service days and pickup rules.
func (p *Planner) reachable(origins, dests []int32) bool {
	tt := p.tt
	seen := make([]bool, len(tt.StopNames))
	isDest := make([]bool, len(tt.StopNames))
	for _, d := range dests {
		isDest[d] = true
	}
	queue := make([]int32, 0, len(origins))
	for _, o := range origins {
		seen[o] = true
		queue = append(queue, o)
	}
	for len(queue) > 0 {
		s := queue[0]
		queue = queue[1:]
		if isDest[s] {
			return true
		}
		for _, t := range tt.adj[tt.adjStart[s]:tt.adjStart[s+1]] {
			if !seen[t] {
				seen[t] = true
				queue = append(queue, t)
			}
		}
	}
	return false
}

// departuresAfter reports whether any bus leaves an origin stop at or after
// Depart on the query day or the one before.
func (p *Planner) departuresAfter(req Request, act [2][]bool) bool {
	tt := p.tt
	fromOrigin := make([]bool, len(tt.StopNames))
	for _, o := range req.Origins {
		fromOrigin[o] = true
	}
	for _, c := range tt.Conns {
		if !fromOrigin[c.From] {
			continue
		}
		if act[0][c.Service] && c.Dep >= req.Depart {
			return true
		}
		if act[1][c.Service] && c.Dep-daySecs >= req.Depart {
			return true
		}
	}
	return false
}

func lowerBound(conns []Conn, t int32) int {
	return sort.Search(len(conns), func(i int) bool { return conns[i].Dep >= t })
}

func anyTrue(b []bool) bool {
	for _, v := range b {
		if v {
			return true
		}
	}
	return false
}

func minutesText(secs int32) string {
	if secs%60 == 0 {
		return fmt.Sprintf("%d min", secs/60)
	}
	return (time.Duration(secs) * time.Second).String()
}
