"""Tests for planner.py. Interface: .herd/tasks/journey-planner/SPEC.md.

Two independent references live here: `brute` (try every sequence of rides, small networks only) and `csa`
(scan of all connections until nothing improves, any size). `validate` checks a reported journey against the feed.
"""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANNER = os.path.join(ROOT, "planner.py")
DATA = os.path.join(ROOT, "tests", "data")
TMP = tempfile.mkdtemp(prefix="planner-tests-")
_n = [0]


# ---------- network model: routes = [{"id", "stops", "trips": [(arr_list, dep_list)]}], times in minutes ----------
def hhmm(m):
    return "%02d:%02d" % divmod(int(m), 60)


def rand_net(rng, n_stops, n_routes, max_trips, rlen=(2, 4), loops=False, dwell=False,
             tmin=0, tmax=1700, maxhop=20, zero=False):
    stops = ["S%d" % i for i in range(n_stops)]
    routes = []
    for r in range(n_routes):
        L = rng.randint(*rlen)
        if loops:
            st = [rng.choice(stops)]
            while len(st) < L:
                s = rng.choice(stops)
                if s != st[-1]:
                    st.append(s)
        else:
            st = rng.sample(stops, min(L, n_stops))
        trips = []
        for _ in range(rng.randint(1, max_trips)):
            t = rng.randint(tmin, tmax)
            arr, dep = [], []
            for k in range(len(st)):
                if k:
                    t += rng.randint(0 if zero else 1, maxhop)
                arr.append(t)
                if dwell:
                    t += rng.randint(0, 5)
                dep.append(t)
            trips.append((arr, dep))
        routes.append({"id": "R%d" % r, "stops": st, "trips": trips})
    return {"stops": stops, "routes": routes}


def make_feed(net, rng=None, wrap_prob=0.0, names=None, objects=False, seconds=False, short_hour=False):
    """The feed as the human would write it. Same network, different spellings."""
    rng = rng or random.Random(0)

    def fmt(t, wrap):
        if wrap:
            t -= 1440
        h, m = divmod(int(t), 60)
        s = ("%d:%02d" if short_hour and h < 10 else "%02d:%02d") % (h, m)
        return s + ":00" if seconds else s

    routes = []
    for r in net["routes"]:
        trips = []
        for arr, dep in r["trips"]:
            flat = []
            for a, d in zip(arr, dep):
                flat += [a, d]
            strs = [fmt(t, k > 0 and t >= 1440 and rng.random() < wrap_prob) for k, t in enumerate(flat)]
            entry = []
            for k in range(len(arr)):
                a, d = strs[2 * k], strs[2 * k + 1]
                if arr[k] == dep[k] and not objects:
                    entry.append(a)
                else:
                    entry.append({"arrive": a, "depart": d})
            trips.append(entry)
        routes.append({"id": r["id"], "stops": r["stops"], "trips": trips})
    stops = [{"id": s, **({"name": names[s]} if names and s in names else {})} for s in net["stops"]]
    return {"stops": stops, "routes": routes}


# ---------- references ----------
def brute(net, o, d, depart, mc):
    if o == d:
        return depart
    best = [None]
    maxlegs = len(net["stops"])

    def dfs(stop, t, last, legs):
        if legs >= maxlegs:
            return
        for ri, r in enumerate(net["routes"]):
            for ti, (arr, dep) in enumerate(r["trips"]):
                for i, s in enumerate(r["stops"]):
                    if s != stop:
                        continue
                    need = t if (last is None or last == (ri, ti)) else t + mc
                    if dep[i] < need:
                        continue
                    for j in range(i + 1, len(r["stops"])):
                        a = arr[j]
                        if best[0] is not None and a >= best[0]:
                            continue
                        if r["stops"][j] == d:
                            best[0] = a
                            continue
                        dfs(r["stops"][j], a, (ri, ti), legs + 1)

    dfs(o, depart, None, 0)
    return best[0]


def connections(net):
    conns = []
    for ri, r in enumerate(net["routes"]):
        for ti, (arr, dep) in enumerate(r["trips"]):
            for i in range(len(r["stops"]) - 1):
                conns.append((dep[i], arr[i + 1], r["stops"][i], r["stops"][i + 1], (ri, ti), i))
    conns.sort()
    return conns


def csa(net, o, d, depart, mc, conns=None):
    if o == d:
        return depart
    conns = conns if conns is not None else connections(net)
    ea = {o: depart - mc}
    boarded = {}
    changed = True
    while changed:
        changed = False
        for dep, arr, f, t, trip, pos in conns:
            ok = (f in ea and ea[f] + mc <= dep) or (trip in boarded and boarded[trip] <= pos)
            if not ok:
                continue
            if trip not in boarded or boarded[trip] > pos:
                boarded[trip] = pos
                changed = True
            if t not in ea or arr < ea[t]:
                ea[t] = arr
                changed = True
    return ea.get(d) if d != o else depart


def validate(tc, net, j, o, d, depart, mc):
    """Recount a reported journey from the output alone and the feed (separate code)."""
    tc.assertTrue(j["found"])
    legs = j["legs"]
    if not legs:
        tc.assertEqual(o, d)
        tc.assertAlmostEqual(j["arrival_minutes"], depart)
        return
    tc.assertEqual(legs[0]["from"], o)
    tc.assertEqual(legs[-1]["to"], d)
    tc.assertAlmostEqual(j["arrival_minutes"], legs[-1]["arrive_minutes"])
    routes = {r["id"]: r for r in net["routes"]}
    cands = []
    for lg in legs:
        tc.assertIn(lg["route"], routes)
        r = routes[lg["route"]]
        found = []
        for ti, (arr, dep) in enumerate(r["trips"]):
            for i, s in enumerate(r["stops"]):
                if s != lg["from"] or abs(dep[i] - lg["depart_minutes"]) > 1e-6:
                    continue
                for k in range(i + 1, len(r["stops"])):
                    if r["stops"][k] == lg["to"] and abs(arr[k] - lg["arrive_minutes"]) < 1e-6:
                        found.append((ti, i, k))
        tc.assertTrue(found, "leg is not in the timetable: %r" % (lg,))
        cands.append(found)
    tc.assertGreaterEqual(legs[0]["depart_minutes"], depart - 1e-6)
    for a in range(len(legs) - 1):
        l1, l2 = legs[a], legs[a + 1]
        tc.assertEqual(l1["to"], l2["from"])
        if l2["depart_minutes"] >= l1["arrive_minutes"] + mc - 1e-6:
            continue
        same = l1["route"] == l2["route"] and any(
            t1 == t2 and k1 <= i2 for (t1, i1, k1) in cands[a] for (t2, i2, k2) in cands[a + 1])
        tc.assertTrue(same, "change at %s shorter than %s min" % (l1["to"], mc))


# ---------- running the program ----------
def write(feed):
    _n[0] += 1
    p = os.path.join(TMP, "feed%d.json" % _n[0])
    with open(p, "w") as f:
        json.dump(feed, f)
    return p


def run_raw(path, o, d, depart, mc=None, js=True, extra=(), timeout=120):
    cmd = [sys.executable, PLANNER, path, "--from", o, "--to", d, "--depart", depart]
    if mc is not None:
        cmd += ["--min-change", str(mc)]
    if js:
        cmd.append("--json")
    cmd += list(extra)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def query(tc, feed, o, d, depart, mc=None, js=True):
    path = feed if isinstance(feed, str) else write(feed)
    p = run_raw(path, o, d, depart, mc, js)
    tc.assertEqual(p.returncode, 0, p.stderr)
    tc.assertNotIn("Traceback", p.stderr)
    return json.loads(p.stdout) if js else p.stdout


def compare(tc, net, feed, o, d, depart, mc, ref_fn=csa, mcarg="same"):
    arg = mc if mcarg == "same" else mcarg
    j = query(tc, feed, o, d, hhmm(depart), arg)
    eff = 3 if arg is None else mc
    ref = ref_fn(net, o, d, depart, eff)
    if ref is None:
        tc.assertFalse(j["found"], "program found a journey the reference says is impossible: %r" % (j,))
    else:
        tc.assertTrue(j["found"], "program says no journey; reference arrives at %s" % ref)
        tc.assertAlmostEqual(j["arrival_minutes"], ref, msg="arrival differs from reference")
        validate(tc, net, j, o, d, depart, eff)
    return j


def hand_net(routes, stops="ABCDE"):
    """routes: list of (id, [stops], [[times...], ...]) with times in "HH:MM" -> net with minutes."""
    def mins(s):
        h, m = s.split(":")
        return int(h) * 60 + int(m)
    out = []
    for rid, st, trips in routes:
        out.append({"id": rid, "stops": list(st), "trips": [([mins(x) for x in t], [mins(x) for x in t]) for t in trips]})
    return {"stops": list(stops), "routes": out}


# ---------- C1 earliest arrival ----------
class TestEarliest(unittest.TestCase):
    def test_brute_force_oracle_small_networks(self):
        rng = random.Random(101)
        found = nothing = 0
        for n in range(150):
            net = rand_net(rng, rng.randint(3, 5), rng.randint(2, 3), 3, rlen=(2, 4), tmin=480, tmax=560, maxhop=12,
                           zero=rng.random() < 0.2)
            o, d = rng.sample(net["stops"], 2)
            depart = rng.randint(470, 520)
            mc = rng.choice([None, 0, 1, 3, 5, 10])
            feed = make_feed(net)
            ref_b = brute(net, o, d, depart, 3 if mc is None else mc)
            ref_c = csa(net, o, d, depart, 3 if mc is None else mc)
            self.assertEqual(ref_b, ref_c, "references disagree (test bug)")
            compare(self, net, feed, o, d, depart, mc, ref_fn=brute, mcarg=mc)
            found += ref_b is not None
            nothing += ref_b is None
        self.assertGreater(found, 20)
        self.assertGreater(nothing, 5)

    def test_waiting_for_a_later_faster_bus(self):
        net = hand_net([("slow", "AB", [["08:00", "09:00"]]), ("fast", "AB", [["08:30", "08:40"]])])
        j = query(self, net_feed(net), "A", "B", "08:00")
        self.assertEqual(j["arrival_minutes"], 8 * 60 + 40)
        self.assertEqual([l["route"] for l in j["legs"]], ["fast"])

    def test_earliest_not_fewest_changes(self):
        net = hand_net([("direct", "AD", [["08:00", "10:00"]]),
                        ("a", "AB", [["08:00", "08:10"]]), ("b", "BC", [["08:15", "08:25"]]), ("c", "CD", [["08:30", "08:45"]])])
        j = query(self, net_feed(net), "A", "D", "07:50")
        self.assertEqual(j["arrival_minutes"], 8 * 60 + 45)
        self.assertEqual(len(j["legs"]), 3)


def net_feed(net):
    return make_feed(net)


# ---------- C2 minimum change time ----------
class TestMinChange(unittest.TestCase):
    NET = hand_net([("R1", "AB", [["08:00", "08:10"]]),
                    ("R2", "BC", [["08:12", "08:20"], ["08:13", "08:30"]])])

    def arr(self, mc):
        j = query(self, net_feed(self.NET), "A", "C", "07:55", mc)
        return j["arrival_minutes"] if j["found"] else None

    def test_default_is_three_minutes(self):
        self.assertEqual(self.arr(None), 8 * 60 + 30)  # 2-minute change refused, 3-minute taken

    def test_configurable(self):
        self.assertEqual(self.arr(2), 8 * 60 + 20)
        self.assertEqual(self.arr(0), 8 * 60 + 20)
        self.assertEqual(self.arr(3), 8 * 60 + 30)
        self.assertIsNone(self.arr(4))
        self.assertIsNone(self.arr(60))

    def test_staying_on_the_bus_is_not_a_change(self):
        net = hand_net([("R1", "ABC", [["08:00", "08:10", "08:12"]])])
        j = query(self, net_feed(net), "A", "C", "08:00", 60)
        self.assertEqual(j["arrival_minutes"], 8 * 60 + 12)
        self.assertEqual(len(j["legs"]), 1)

    def test_no_change_time_at_the_start_stop(self):
        net = hand_net([("R1", "AB", [["08:00", "08:10"]])])
        j = query(self, net_feed(net), "A", "B", "08:00", 30)
        self.assertTrue(j["found"])

    def test_two_trips_of_one_route_still_a_change(self):
        net = hand_net([("R1", "ABC", [["08:00", "08:10", "08:20"], ["08:11", "08:21", "08:31"]]),
                        ("X", "AB", [["08:00", "08:10"]])], stops="ABC")
        # trip 1 to B (08:10), board trip 2 at B 08:21 is a change: allowed, but staying on trip 1 reaches C at 08:20
        j = query(self, net_feed(net), "A", "C", "08:00")
        self.assertEqual(j["arrival_minutes"], 8 * 60 + 20)

    def test_random_networks_with_random_min_change(self):
        rng = random.Random(202)
        for _ in range(120):
            net = rand_net(rng, 8, 6, 4, rlen=(2, 5), tmin=480, tmax=600, maxhop=10)
            o, d = rng.sample(net["stops"], 2)
            mc = rng.choice([0, 1, 2, 3, 5, 8, 15])
            compare(self, net, make_feed(net), o, d, rng.randint(470, 540), mc)

    def test_bad_min_change_refused(self):
        path = write(net_feed(self.NET))
        for bad in ["-1", "abc", ""]:
            p = run_raw(path, "A", "C", "08:00", bad)
            self.assertEqual(p.returncode, 1)
            self.assertTrue(p.stderr.strip())
            self.assertNotIn("Traceback", p.stderr)


# ---------- C3 any network, whatever the timetables ----------
class TestShapes(unittest.TestCase):
    def family(self, seed, count, **kw):
        rng = random.Random(seed)
        for _ in range(count):
            net = rand_net(rng, kw.get("n_stops", 12), kw.get("n_routes", 8),
                           kw.get("max_trips", 4), rlen=kw.get("rlen", (2, 6)), loops=kw.get("loops", False),
                           dwell=kw.get("dwell", False), tmin=kw.get("tmin", 400), tmax=kw.get("tmax", 700),
                           maxhop=kw.get("maxhop", 15), zero=kw.get("zero", False))
            o, d = rng.sample(net["stops"], 2)
            mc = rng.choice([None, 0, 3, 7])
            feed = make_feed(net, rng, wrap_prob=kw.get("wrap", 0.0))
            compare(self, net, feed, o, d, rng.randint(kw.get("tmin", 400) - 20, kw.get("tmax", 700)), mc, mcarg=mc)

    def test_overnight_and_midnight_wrap(self):
        self.family(1, 60, tmin=1300, tmax=1500, wrap=0.7)

    def test_loop_routes_repeat_stops(self):
        self.family(2, 60, loops=True, rlen=(3, 7))

    def test_buses_that_wait_at_stops(self):
        self.family(3, 60, dwell=True)

    def test_zero_length_hops_and_zero_change(self):
        self.family(4, 60, zero=True, maxhop=2)

    def test_dense_and_sparse(self):
        self.family(5, 40, n_stops=30, n_routes=40, max_trips=6, rlen=(3, 8))
        self.family(6, 40, n_stops=30, n_routes=4, max_trips=2, rlen=(2, 3))

    def test_identical_and_overtaking_trips(self):
        net = hand_net([("R", "ABC", [["08:00", "08:30", "09:00"], ["08:00", "08:30", "09:00"], ["08:05", "08:10", "08:20"]])],
                       stops="ABC")
        j = query(self, net_feed(net), "A", "C", "08:00")
        self.assertEqual(j["arrival_minutes"], 8 * 60 + 20)

    def test_degenerate_feeds(self):
        feed = {"stops": [{"id": "A"}, {"id": "B"}, {"id": "Z"}],
                "routes": [{"id": "empty", "stops": ["A", "B"], "trips": []},
                           {"id": "one", "stops": ["A"], "trips": [["08:00"]]},
                           {"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}]}
        self.assertTrue(query(self, feed, "A", "B", "08:00")["found"])
        self.assertFalse(query(self, feed, "A", "Z", "08:00")["found"])
        self.assertFalse(query(self, {"stops": [{"id": "A"}, {"id": "B"}], "routes": []}, "A", "B", "08:00")["found"])

    def test_very_long_chain_of_changes(self):
        n = 600
        stops = ["C%d" % i for i in range(n + 1)]
        routes = [{"id": "L%d" % i, "stops": [stops[i], stops[i + 1]],
                   "trips": [[hhmm(4 * i), hhmm(4 * i + 1)]]} for i in range(n)]
        feed = {"stops": [{"id": s} for s in stops], "routes": routes}
        j = query(self, feed, stops[0], stops[n], "00:00")
        self.assertTrue(j["found"])
        self.assertEqual(len(j["legs"]), n)
        self.assertEqual(j["arrival_minutes"], 4 * (n - 1) + 1)
        self.assertFalse(query(self, feed, stops[0], stops[n], "00:00", 4)["found"])

    def test_medium_random_networks_against_reference(self):
        self.family(7, 25, n_stops=60, n_routes=25, max_trips=8, rlen=(3, 10), tmin=300, tmax=900)


# ---------- C4 fast, and clear when not possible ----------
class TestScale(unittest.TestCase):
    def test_large_network_within_budget(self):
        rng = random.Random(77)
        net = rand_net(rng, 5000, 400, 60, rlen=(20, 30), tmin=300, tmax=1200, maxhop=4)
        trips = sum(len(r["trips"]) for r in net["routes"])
        self.assertGreater(trips, 5000)
        path = write(make_feed(net, rng))
        conns = connections(net)
        asked = served = 0
        while served < 3 or asked < 4:
            o, d = rng.sample(net["stops"], 2)
            depart = rng.randint(300, 900)
            ref = csa(net, o, d, depart, 3, conns)
            if ref is None and asked >= 1 and served < 3:
                continue
            asked += 1
            t0 = time.time()
            p = run_raw(path, o, d, hhmm(depart))
            dt = time.time() - t0
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertLess(dt, 10.0, "query took %.1fs" % dt)
            j = json.loads(p.stdout)
            if ref is None:
                self.assertFalse(j["found"])
            else:
                served += 1
                self.assertTrue(j["found"])
                self.assertAlmostEqual(j["arrival_minutes"], ref)
                validate(self, net, j, o, d, depart, 3)


class TestNoJourney(unittest.TestCase):
    NET = hand_net([("R1", "AB", [["08:00", "08:10"]]), ("R2", "CD", [["08:00", "08:10"]])])

    def check_none(self, o, d, t, mc=None):
        feed = net_feed(self.NET)
        j = query(self, feed, o, d, t, mc)
        self.assertFalse(j["found"])
        self.assertIn("No journey possible", j["message"])
        text = query(self, feed, o, d, t, mc, js=False)
        self.assertIn("No journey possible", text)
        self.assertNotIn("Take ", text)
        self.assertNotIn("Journey from", text)

    def test_disconnected(self):
        self.check_none("A", "D", "07:00")

    def test_wrong_direction(self):
        self.check_none("B", "A", "07:00")

    def test_departure_after_last_bus(self):
        self.check_none("A", "B", "08:01")

    def test_change_too_short(self):
        net = hand_net([("R1", "AB", [["08:00", "08:10"]]), ("R2", "BC", [["08:12", "08:20"]])])
        j = query(self, net_feed(net), "A", "C", "08:00")
        self.assertFalse(j["found"])

    def test_same_stop_is_not_an_impossible_journey(self):
        j = query(self, net_feed(self.NET), "A", "A", "07:00")
        self.assertTrue(j["found"])
        self.assertEqual(j["legs"], [])

    def test_unknown_stop_is_an_error_not_no_journey(self):
        p = run_raw(write(net_feed(self.NET)), "A", "NOPE", "08:00")
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stderr.strip())
        self.assertEqual(p.stdout.strip(), "")


# ---------- C5 output lists the buses and the changes ----------
class TestOutput(unittest.TestCase):
    def test_text_lists_buses_and_change_stops(self):
        net = hand_net([("R1", "ABC", [["08:05", "08:15", "08:25"]]), ("R2", "CD", [["08:30", "08:50"]])], stops="ABCD")
        names = {"A": "Alpha", "C": "Central"}
        text = query(self, make_feed(net, names=names), "A", "D", "08:00", js=False)
        lines = text.strip().splitlines()
        self.assertEqual(lines[0], "Journey from Alpha to D, leaving 08:00, arriving 08:50")
        self.assertEqual(lines[1], "Take R1: Alpha 08:05 -> Central 08:25")
        self.assertEqual(lines[2], "Change at Central (5 min)")
        self.assertEqual(lines[3], "Take R2: Central 08:30 -> D 08:50")
        self.assertEqual(len(lines), 4)

    def test_next_day_suffix(self):
        net = hand_net([("N", "AB", [["23:50", "24:10"]])], stops="AB")
        text = query(self, make_feed(net), "A", "B", "23:00", js=False)
        self.assertIn("B 00:10+1d", text)


# ---------- recount: every number in the text recomputed from the output itself ----------
TIME = r"(\d\d:\d\d(?::\d\d)?)(?:\+(\d+)d)?"


def parse_time(h, day):
    parts = [int(x) for x in h.split(":")]
    secs = parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) > 2 else 0)
    return (secs + 86400 * int(day or 0)) / 60.0


class TestRecount(unittest.TestCase):
    def recount_text(self, net, o, d, depart, mc):
        feed = make_feed(net)
        text = query(self, feed, o, d, hhmm(depart), mc, js=False)
        j = query(self, feed, o, d, hhmm(depart), mc)
        ref = csa(net, o, d, depart, 3 if mc is None else mc)
        if ref is None:
            self.assertIn("No journey possible", text)
            return
        validate(self, net, j, o, d, depart, 3 if mc is None else mc)
        lines = text.strip().splitlines()
        legs = [re.match(r"Take (\S+): (\S+) " + TIME + r" -> (\S+) " + TIME + "$", l) for l in lines if l.startswith("Take ")]
        self.assertEqual(len(legs), len(j["legs"]))
        changes = [re.match(r"Change at (\S+) \(([\d.]+) min\)$", l) for l in lines if l.startswith("Change at")]
        self.assertEqual(len(changes), max(0, len(legs) - 1))
        for k, m in enumerate(legs):
            self.assertIsNotNone(m, lines)
            self.assertEqual(m.group(1), j["legs"][k]["route"])
            self.assertAlmostEqual(parse_time(m.group(3), m.group(4)), j["legs"][k]["depart_minutes"])
            self.assertAlmostEqual(parse_time(m.group(6), m.group(7)), j["legs"][k]["arrive_minutes"])
            if k:
                wait = j["legs"][k]["depart_minutes"] - j["legs"][k - 1]["arrive_minutes"]
                self.assertAlmostEqual(float(changes[k - 1].group(2)), wait, places=1)
                self.assertEqual(changes[k - 1].group(1), j["legs"][k]["from"])
        head = re.match(r"Journey from (\S+) to (\S+), leaving " + TIME + ", arriving " + TIME + "$", lines[0])
        self.assertIsNotNone(head, lines[0]) if j["legs"] else None
        if j["legs"]:
            self.assertAlmostEqual(parse_time(head.group(5), head.group(6)), ref)

    def test_generated_networks(self):
        rng = random.Random(303)
        for _ in range(60):
            net = rand_net(rng, 8, 6, 4, rlen=(2, 5), tmin=400, tmax=700, maxhop=10)
            o, d = rng.sample(net["stops"], 2)
            self.recount_text(net, o, d, rng.randint(390, 600), rng.choice([None, 0, 3, 6]))

    def test_colliding_names_and_duplicate_trips(self):
        net = hand_net([("R1", "ABC", [["08:00", "08:10", "08:20"], ["08:00", "08:10", "08:20"]]),
                        ("R2", "CD", [["08:25", "08:40"], ["08:25", "08:40"]]),
                        ("R3", "CD", [["08:25", "08:35"]])], stops="ABCD")
        feed = make_feed(net, names={"A": "Same", "B": "Same", "C": "Hub", "D": "Same"})
        j = query(self, feed, "A", "D", "08:00")
        self.assertEqual(j["arrival_minutes"], 8 * 60 + 35)
        validate(self, net, j, "A", "D", 480, 3)
        text = query(self, feed, "A", "C", "08:00", js=False)
        self.assertIn("Take R1: Same 08:00 -> Hub 08:20", text)
        p = run_raw(write(feed), "Same", "C", "08:00")  # ambiguous name
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stderr.strip())
        self.assertEqual(query(self, feed, "Hub", "D", "08:00")["arrival_minutes"], 8 * 60 + 35)


# ---------- refusal: every "no journey" confirmed by simple separate code ----------
class TestRefusal(unittest.TestCase):
    def test_no_journey_matches_plain_search_and_nothing_servable_is_refused(self):
        rng = random.Random(404)
        none = some = 0
        for _ in range(120):
            net = rand_net(rng, 7, 3, 2, rlen=(2, 3), tmin=480, tmax=560, maxhop=10)
            feed = make_feed(net)
            path = write(feed)
            o, d = rng.sample(net["stops"], 2)
            depart = rng.randint(470, 540)
            ref = brute(net, o, d, depart, 3)
            p = run_raw(path, o, d, hhmm(depart))
            self.assertEqual(p.returncode, 0, p.stderr)  # every stop in the feed is servable
            j = json.loads(p.stdout)
            self.assertEqual(j["found"], ref is not None)
            none += ref is None
            some += ref is not None
        self.assertGreater(none, 10)
        self.assertGreater(some, 10)


# ---------- other readings of the input ----------
class TestOtherReading(unittest.TestCase):
    def test_time_spellings_and_stop_names(self):
        rng = random.Random(505)
        for _ in range(40):
            net = rand_net(rng, 8, 6, 3, rlen=(2, 5), tmin=1350, tmax=1500, maxhop=12, dwell=rng.random() < 0.5)
            o, d = rng.sample(net["stops"], 2)
            depart = rng.randint(1340, 1450)
            ref = csa(net, o, d, depart, 3)
            names = {s: "Stop " + s for s in net["stops"]}
            variants = [make_feed(net, rng, 0.0), make_feed(net, rng, 1.0), make_feed(net, rng, 0.5, seconds=True),
                        make_feed(net, rng, 0.0, objects=True, short_hour=True), make_feed(net, rng, 0.3, names=names)]
            deps = [hhmm(depart), "%d:%02d" % divmod(depart, 60), hhmm(depart) + ":00"]
            for k, feed in enumerate(variants):
                oo, dd = (names[o], names[d]) if k == 4 else (o, d)
                for dep in deps:
                    path = write(feed)
                    p = run_raw(path, oo, dd, dep)
                    self.assertEqual(p.returncode, 0, p.stderr)
                    j = json.loads(p.stdout)
                    if ref is None:
                        self.assertFalse(j["found"])
                    else:
                        self.assertTrue(j["found"], (k, dep))
                        self.assertAlmostEqual(j["arrival_minutes"], ref)
                        validate(self, net, j, o, d, depart, 3)


# ---------- bad input ----------
class TestBadInput(unittest.TestCase):
    GOOD = {"stops": [{"id": "A"}, {"id": "B"}],
            "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}]}

    def refused(self, feed, o="A", d="B", t="08:00", raw=None, extra=()):
        if raw is not None:
            path = os.path.join(TMP, "raw%d.txt" % len(os.listdir(TMP)))
            with open(path, "w") as f:
                f.write(raw)
        else:
            path = write(feed)
        p = run_raw(path, o, d, t, extra=extra)
        self.assertEqual(p.returncode, 1, (p.stdout, p.stderr))
        self.assertTrue(p.stderr.strip())
        self.assertNotIn("Traceback", p.stderr)
        self.assertEqual(p.stdout.strip(), "")

    def mod(self, fn):
        import copy
        f = copy.deepcopy(self.GOOD)
        fn(f)
        return f

    def test_feed_file(self):
        p = run_raw(os.path.join(TMP, "missing.json"), "A", "B", "08:00")
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stderr.strip())
        self.assertNotIn("Traceback", p.stderr)
        self.refused(None, raw="")
        self.refused(None, raw="{not json")
        self.refused(None, raw="[1, 2]")
        self.refused(None, raw='{"stops": []}')
        self.refused({}, "A", "B")
        self.refused({"stops": [], "routes": []})
        self.refused(None, raw="\xff\xfe")

    def test_feed_content(self):
        self.refused(self.mod(lambda f: f["routes"][0].__setitem__("stops", ["A", "ZZ"])))
        self.refused(self.mod(lambda f: f["routes"][0].__setitem__("trips", [["08:00"]])))
        self.refused(self.mod(lambda f: f["routes"][0].__setitem__("trips", [["08:00", "banana"]])))
        self.refused(self.mod(lambda f: f["routes"][0].__setitem__("trips", [["08:00", "08:75"]])))
        self.refused(self.mod(lambda f: f["routes"][0].__setitem__("trips", [[800, 810]])))
        self.refused(self.mod(lambda f: f["routes"][0].__setitem__("trips", "none")))
        self.refused(self.mod(lambda f: f["routes"][0].pop("id")))
        self.refused(self.mod(lambda f: f["stops"].append({"name": "no id"})))
        self.refused(self.mod(lambda f: f["stops"].append(7)))

    def test_arguments(self):
        feed = self.GOOD
        self.refused(feed, "NOPE", "B")
        self.refused(feed, "A", "NOPE")
        self.refused(feed, "", "B")
        self.refused(feed, "A", "B", "banana")
        self.refused(feed, "A", "B", "")
        self.refused(feed, "A", "B", "25:99")
        p = subprocess.run([sys.executable, PLANNER], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stderr.strip())
        self.assertNotIn("Traceback", p.stderr)
        p = subprocess.run([sys.executable, PLANNER, write(feed), "--from", "A"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("Traceback", p.stderr)

    def test_collision_contradiction_refused_identical_repeat_accepted(self):
        p = run_raw(os.path.join(DATA, "contradict.json"), "B", "A", "08:00")
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stderr.strip())
        two_routes = self.mod(lambda f: f["routes"].append(
            {"id": "R", "stops": ["B", "A"], "trips": [["09:00", "09:10"]]}))
        self.refused(two_routes)
        same = self.mod(lambda f: (f["stops"].append({"id": "A"}), f["routes"].append(dict(f["routes"][0]))))
        self.assertTrue(query(self, same, "A", "B", "08:00")["found"])

    def test_one_broken_entry_refuses_the_run(self):
        p = run_raw(os.path.join(DATA, "broken_part.json"), "A", "B", "08:00")  # answer would not use R2
        self.assertEqual(p.returncode, 1)
        self.assertTrue(p.stderr.strip())
        self.assertNotIn("Traceback", p.stderr)


if __name__ == "__main__":
    unittest.main()
