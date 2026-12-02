"""Tests of make_images.py: every drawn journey is verified first, and the SVG shows what was verified."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "examples" / "bus-transfer" / "verifier"))
import bus_verify as bv  # noqa: E402
import make_images as mi  # noqa: E402


def hhmm(m):
    return "%02d:%02d" % divmod(m, 60)


class JourneysAreChecked(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.canon, cls.journeys = mi.build()

    def test_journeys_pass_the_verifier(self):
        self.assertGreaterEqual(len(self.journeys), 3)
        for q, ans in self.journeys:
            exp = bv.oracle_arrival(self.canon, q)
            bv.validate_answer(self.canon, q, ans, exp)  # raises when wrong

    def test_some_journey_has_a_change_and_a_wait(self):
        legs = [a["legs"] for _, a in self.journeys]
        self.assertTrue(any(len(x) >= 2 for x in legs), "no journey with a change")
        self.assertTrue(any(q["depart"] < a["legs"][0]["dep"] for q, a in self.journeys), "no initial wait")

    def test_wrong_arrival_is_refused(self):
        q, ans = self.journeys[0]
        bad = dict(ans, arrival=ans["arrival"] + 1)
        with self.assertRaises(SystemExit) as cm:
            mi.check(self.canon, [(q, bad)])
        self.assertNotEqual(cm.exception.code, 0)

    def test_made_up_leg_is_refused(self):
        q, ans = next(j for j in self.journeys if j[1]["legs"])
        legs = [dict(ans["legs"][0], dep=ans["legs"][0]["dep"] + 1)] + ans["legs"][1:]
        with self.assertRaises(SystemExit) as cm:
            mi.check(self.canon, [(q, dict(ans, legs=legs))])
        self.assertNotEqual(cm.exception.code, 0)

    def test_slower_journey_is_refused(self):
        # a real journey but not the earliest: take a later trip of the same route when one exists
        q, ans = next(j for j in self.journeys if len(j[1]["legs"]) == 1)
        leg = ans["legs"][0]
        trips = {t["id"]: t for t in self.canon["trips"]}
        route = trips[leg["trip"]]["route"]
        for t in self.canon["trips"]:
            if t["route"] == route and t["id"] != leg["trip"]:
                st = [x[0] for x in t["times"]]
                if leg["from"] in st and leg["to"] in st and st.index(leg["from"]) < st.index(leg["to"]):
                    d, a = t["times"][st.index(leg["from"])][2], t["times"][st.index(leg["to"])][1]
                    if d >= q["depart"] and a > ans["arrival"]:
                        slow = {"found": True, "arrival": a, "legs": [dict(trip=t["id"], dep=d, arr=a, **{"from": leg["from"], "to": leg["to"]})]}
                        with self.assertRaises(SystemExit):
                            mi.check(self.canon, [(q, slow)])
                        return
        self.skipTest("no slower alternative trip on this network")

    def test_not_possible_wrongly_claimed_is_refused(self):
        q, _ = self.journeys[0]
        with self.assertRaises(SystemExit):
            mi.check(self.canon, [(q, {"found": False})])


class SvgShowsTheJourneys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.canon, cls.journeys = mi.build()
        cls.svg = mi.render(cls.canon, cls.journeys)

    def test_is_svg_without_scripts(self):
        self.assertTrue(self.svg.lstrip().startswith("<svg"))
        self.assertTrue(self.svg.rstrip().endswith("</svg>"))
        self.assertNotIn("<script", self.svg)

    def test_every_stop_drawn_and_named(self):
        for sid, name in self.canon["stops"]:
            self.assertIn(name, self.svg, sid)

    def test_times_recounted_from_the_svg(self):
        # departure, every leg boundary and the arrival appear as text, from the verified answers
        for _, ans in self.journeys:
            for leg in ans["legs"]:
                self.assertIn(hhmm(leg["dep"]), self.svg)
                self.assertIn(hhmm(leg["arr"]), self.svg)
            self.assertIn(hhmm(ans["arrival"]), self.svg)

    def test_one_colour_per_trip(self):
        colours = {}
        for m in re.finditer(r'<(?:polyline|line|path)[^>]*data-trip="([^"]+)"[^>]*stroke="(#[0-9a-fA-F]{6})"', self.svg):
            colours.setdefault(m.group(1), set()).add(m.group(2))
        trips = {leg["trip"] for _, a in self.journeys for leg in a["legs"]}
        self.assertEqual(set(colours), trips)
        self.assertTrue(all(len(c) == 1 for c in colours.values()))
        self.assertEqual(len({next(iter(c)) for c in colours.values()}), len(colours), "two trips share a colour")

    def test_change_points_marked(self):
        n = sum(len(a["legs"]) - 1 for _, a in self.journeys if a["legs"])
        self.assertGreaterEqual(n, 1)
        self.assertEqual(len(re.findall(r'data-change="1"', self.svg)), n)

    def test_time_axis_panel(self):
        self.assertIn('id="timeline"', self.svg)
        self.assertEqual(len(re.findall(r'data-wait="1"', self.svg)), self.waits())

    def waits(self):
        n = 0
        for q, a in self.journeys:
            if not a["legs"]:
                continue
            n += q["depart"] < a["legs"][0]["dep"]
            n += sum(b["dep"] > x["arr"] for x, b in zip(a["legs"], a["legs"][1:]))
        return n


class ScriptRuns(unittest.TestCase):
    def test_script_writes_svg_and_is_deterministic(self):
        out = HERE / "journey.svg"
        r = subprocess.run([sys.executable, str(HERE / "make_images.py")], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        first = out.read_bytes()
        subprocess.run([sys.executable, str(HERE / "make_images.py")], cwd=ROOT, check=True, capture_output=True)
        self.assertEqual(first, out.read_bytes())
        self.assertGreater(len(first), 1000)

    def test_png_and_readme(self):
        self.assertEqual((HERE / "journey.png").read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertIn("images/journey", (ROOT / "examples/bus-transfer/README.md").read_text())


if __name__ == "__main__":
    unittest.main()
