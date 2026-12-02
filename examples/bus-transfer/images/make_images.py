#!/usr/bin/env python3
"""Render the bus-transfer journey image as SVG with the standard library only. Run from the repository root:

  python3 examples/bus-transfer/images/make_images.py

  journey.svg   one radial network (verifier generator, size S, seed 0) and four journeys planned by the
                stored run runs/haiku-herd-r01 through its adapter: a map (one colour per trip, change points
                ringed) and a time axis (rides, waits and arrivals). Every journey is checked by the verifier
                before it is drawn; a wrong one stops the script with a non-zero exit and writes nothing.
"""
import html
import importlib.util
import itertools
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
VERIFIER = ROOT / "examples" / "bus-transfer" / "verifier"
ADAPTER = ROOT / "examples" / "bus-transfer" / "adapters" / "haiku-herd-r01.py"
PROJECT = ROOT / "examples" / "bus-transfer" / "runs" / "haiku-herd-r01"

sys.dont_write_bytecode = True  # the stored run and the verifier are read only
sys.path.insert(0, str(VERIFIER))
import bus_verify as bv  # noqa: E402

FONT = "-apple-system,Segoe UI,Helvetica,Arial,sans-serif"
TRIP_COLOURS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00", "#56B4E9", "#6A3D9A", "#8C510A"]
INK, MUTED, GRID, CHANGE = "#222222", "#555555", "#dddddd", "#111111"
N_JOURNEYS = 4
CANDIDATE_DEPARTS = range(480, 1200, 40)  # minutes of the day, scanned in this fixed order
STEP = 50  # map distance between rings
MAP_CX, MAP_CY = 290, 352
TL_X0, TL_X1 = 160, 1150  # timeline x range
ROW_H, TL_TOP = 80, 640


def hhmm(minutes):
    return "%02d:%02d" % divmod(minutes, 60)


def esc(text):
    return html.escape(str(text), quote=True)


def load_adapter():
    spec = importlib.util.spec_from_file_location("haiku_herd_r01", ADAPTER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def candidates(canon):
    """Every ordered pair of stops at every candidate departure: a fixed, deterministic scan."""
    ids = [sid for sid, _ in canon["stops"]]
    return [{"from": a, "to": b, "depart": d}
            for a, b in itertools.permutations(ids, 2) for d in CANDIDATE_DEPARTS]


def trip_ids(ans):
    return {leg["trip"] for leg in ans["legs"]}


def choose(found):
    """Four journeys: one with a change, one that waits before its first bus, then the rest.
    Each pick has a stop pair no earlier pick has, and shares as few trips as possible with them.
    found holds (index, query, answer)."""
    chosen = []

    def take(why, pred):
        taken = {c[0] for c in chosen}
        pairs = {(c[1]["from"], c[1]["to"]) for c in chosen}
        used = set().union(*[trip_ids(a) for _, _, a in chosen]) if chosen else set()
        pool = [c for c in found if c[0] not in taken and (c[1]["from"], c[1]["to"]) not in pairs
                and pred(c[1], c[2])]
        if not pool:
            sys.exit(f"make_images: no found journey {why}")
        chosen.append(min(pool, key=lambda c: (len(trip_ids(c[2]) & used), c[0])))

    take("has a change", lambda q, a: len(a["legs"]) >= 2)
    take("waits before its first bus", lambda q, a: q["depart"] < a["legs"][0]["dep"])
    while len(chosen) < N_JOURNEYS:
        take("is found", lambda q, a: True)
    journeys = [(q, a) for _, q, a in chosen]
    return sorted(journeys, key=lambda j: j[0]["depart"])


def check(canon, journeys):
    """Refuse the whole picture when any journey fails the verifier's oracle or journey checks."""
    for q, ans in journeys:
        expected = bv.oracle_arrival(canon, q)
        try:
            bv.validate_answer(canon, q, ans, expected)
        except AssertionError as err:
            print(f"make_images: journey {q} refused: {err}", file=sys.stderr)
            sys.exit(1)


def build():
    canon = bv.make_case("radial", "S", 0)
    scan = candidates(canon)
    answers = load_adapter().worker(PROJECT, dict(canon, queries=scan))["answers"]
    found = [(i, q, a) for i, (q, a) in enumerate(zip(scan, answers)) if a.get("found") and a.get("legs")]
    journeys = choose(found)
    check(canon, journeys)
    return canon, journeys


def layout(canon):
    """Hub at the centre. Stop i (index i, hub is 0) sits on spoke (i-1)%k at ring (i-1)//k, radius (ring+1)*STEP."""
    k = max(3, (len(canon["stops"]) - 1) // 10)
    pos = {canon["stops"][0][0]: (MAP_CX, MAP_CY)}
    for i, (sid, _) in enumerate(canon["stops"][1:]):
        spoke, ring = i % k, i // k
        r = (ring + 1) * STEP
        ang = spoke * 2 * math.pi / k
        pos[sid] = (MAP_CX + r * math.cos(ang), MAP_CY + r * math.sin(ang))
    return pos, k


def colours_for(journeys):
    colour = {}
    for _, ans in journeys:
        for leg in ans["legs"]:
            if leg["trip"] not in colour:
                if len(colour) == len(TRIP_COLOURS):
                    sys.exit("make_images: more trips than colours; colours are never cycled")
                colour[leg["trip"]] = TRIP_COLOURS[len(colour)]
    return colour


def map_svg(canon, journeys, pos, k, colour):
    n = len(canon["stops"])
    out = ['<g id="map">']
    for ring in range((n - 2) // k + 1):
        out.append(f'<circle cx="{MAP_CX}" cy="{MAP_CY}" r="{(ring + 1) * STEP}" fill="none" stroke="{GRID}" stroke-dasharray="3 4"/>')
    # legs: parallel legs on the same pair are offset sideways by a few pixels so none hides another
    counts = Counter(tuple(sorted((leg["from"], leg["to"]))) for _, ans in journeys for leg in ans["legs"])
    seen = Counter()
    for _, ans in journeys:
        for leg in ans["legs"]:
            key = tuple(sorted((leg["from"], leg["to"])))
            j = seen[key]
            seen[key] += 1
            (xa, ya), (xb, yb) = pos[key[0]], pos[key[1]]
            length = math.hypot(xb - xa, yb - ya)
            off = (j - (counts[key] - 1) / 2) * 6
            nx, ny = -(yb - ya) / length * off, (xb - xa) / length * off
            x1, y1 = pos[leg["from"]]
            x2, y2 = pos[leg["to"]]
            out.append(f'<line data-trip="{esc(leg["trip"])}" stroke="{colour[leg["trip"]]}" '
                       f'x1="{x1 + nx:.1f}" y1="{y1 + ny:.1f}" x2="{x2 + nx:.1f}" y2="{y2 + ny:.1f}" '
                       f'stroke-width="4" stroke-linecap="round" opacity=".9"/>')
    for _, ans in journeys:
        for a_leg, b_leg in zip(ans["legs"], ans["legs"][1:]):
            x, y = pos[a_leg["to"]]
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="11" fill="none" stroke="{CHANGE}" stroke-width="2.5" data-change="1"/>')
    for i, (sid, name) in enumerate(canon["stops"]):
        x, y = pos[sid]
        if i == 0:
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{INK}"/>')
            out.append(f'<text x="{x - 12:.1f}" y="{y + 4:.1f}" text-anchor="end" font-size="10" fill="{INK}">{esc(name)}</text>')
            continue
        ring = (i - 1) // k
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#ffffff" stroke="{INK}" stroke-width="1.5"/>')
        # the horizontal spoke: label above or below by ring parity; other spokes: label beside the stop
        # (left of it on the left-hand spokes), so neighbours on one spoke stay apart
        if abs(y - MAP_CY) < 0.5:
            anchor = "middle"
            tx, ty = x, (y - 16 if ring % 2 == 0 else y + 22)
        elif x < MAP_CX:
            anchor, tx, ty = "end", x - 16, y + 4
        else:
            anchor, tx, ty = "start", x + 16, y + 4
        out.append(f'<text x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}" font-size="10" fill="{INK}" '
                   f'stroke="#ffffff" stroke-width="3" paint-order="stroke">{esc(name)}</text>')
    out.append("</g>")
    return "".join(out)


def timeline_svg(journeys, colour):
    t0 = min(q["depart"] for q, _ in journeys) // 30 * 30
    t1 = -(-max(a["arrival"] for _, a in journeys) // 30) * 30

    def x(m):
        return TL_X0 + (m - t0) * (TL_X1 - TL_X0) / (t1 - t0)

    bottom = TL_TOP + ROW_H * len(journeys)
    out = ['<g id="timeline">',
           f'<text x="20" y="{TL_TOP - 12}" font-size="13" font-weight="bold" fill="{INK}">Time axis: one row per journey</text>']
    for m in range(t0, t1 + 1, 30):
        out.append(f'<line x1="{x(m):.1f}" y1="{TL_TOP}" x2="{x(m):.1f}" y2="{bottom}" stroke="{GRID}"/>')
        out.append(f'<text x="{x(m):.1f}" y="{bottom + 18}" text-anchor="middle" font-size="11" fill="{MUTED}">{hhmm(m)}</text>')
    out.append(f'<line x1="{TL_X0}" y1="{bottom}" x2="{TL_X1}" y2="{bottom}" stroke="{MUTED}"/>')
    for j, (q, ans) in enumerate(journeys):
        top = TL_TOP + ROW_H * j
        legs = ans["legs"]
        out.append(f'<text x="20" y="{top + 14}" font-size="12" font-weight="bold" fill="{INK}">Journey {j + 1}</text>')
        out.append(f'<text x="20" y="{top + 32}" font-size="11" fill="{MUTED}">depart {hhmm(q["depart"])}</text>')
        out.append(f'<text x="20" y="{top + 48}" font-size="11" fill="{MUTED}">arrive {hhmm(ans["arrival"])}</text>')
        bar_y = top + 30
        if legs[0]["dep"] > q["depart"]:
            out.append(f'<rect data-wait="1" x="{x(q["depart"]):.1f}" y="{bar_y}" width="{x(legs[0]["dep"]) - x(q["depart"]):.1f}" '
                       f'height="18" fill="url(#wait)" stroke="#8a8a8a" stroke-width="0.8"/>')
        for i, leg in enumerate(legs):
            if i and leg["dep"] > legs[i - 1]["arr"]:
                out.append(f'<rect data-wait="1" x="{x(legs[i - 1]["arr"]):.1f}" y="{bar_y}" '
                           f'width="{x(leg["dep"]) - x(legs[i - 1]["arr"]):.1f}" height="18" fill="url(#wait)" stroke="#8a8a8a" stroke-width="0.8"/>')
            x0, x1 = x(leg["dep"]), x(leg["arr"])
            out.append(f'<rect data-trip="{esc(leg["trip"])}" x="{x0:.1f}" y="{bar_y}" width="{max(x1 - x0, 3):.1f}" '
                       f'height="18" fill="{colour[leg["trip"]]}"/>')
            label = f'{leg["trip"]} {hhmm(leg["dep"])}-{hhmm(leg["arr"])}'
            ly = bar_y - 6 if i % 2 == 0 else bar_y + 36  # neighbouring labels go on opposite sides
            out.append(f'<text x="{x0:.1f}" y="{ly}" font-size="10.5" fill="{INK}">{esc(label)}</text>')
    out.append("</g>")
    return "".join(out)


def legend_svg(canon, journeys, colour):
    out = ['<g id="legend">', f'<text x="600" y="84" font-size="13" font-weight="bold" fill="{INK}">Trips on the map</text>']
    y = 106
    for trip, c in colour.items():
        out.append(f'<rect x="600" y="{y - 9}" width="22" height="8" fill="{c}"/>')
        out.append(f'<text x="630" y="{y}" font-size="11" fill="{INK}">{esc(trip)}</text>')
        y += 17
    y += 14
    out.append(f'<circle cx="611" cy="{y - 4}" r="5" fill="#ffffff" stroke="{INK}" stroke-width="1.5"/>')
    out.append(f'<text x="630" y="{y}" font-size="11" fill="{INK}">stop</text>')
    y += 22
    out.append(f'<circle cx="611" cy="{y - 4}" r="9" fill="none" stroke="{CHANGE}" stroke-width="2.5"/>')
    out.append(f'<text x="630" y="{y}" font-size="11" fill="{INK}">change: get off one bus, board the next</text>')
    y += 22
    out.append(f'<rect x="600" y="{y - 10}" width="22" height="12" fill="url(#wait)" stroke="#8a8a8a" stroke-width="0.8"/>')
    out.append(f'<text x="630" y="{y}" font-size="11" fill="{INK}">wait: before the first bus, or between two buses</text>')
    y += 34
    out.append(f'<text x="600" y="{y}" font-size="13" font-weight="bold" fill="{INK}">Journeys</text>')
    y += 20
    for j, (q, ans) in enumerate(journeys):
        n_legs = len(ans["legs"])
        out.append(f'<text x="600" y="{y}" font-size="11" fill="{INK}">Journey {j + 1}: {esc(q["from"])} to {esc(q["to"])}, '
                   f'depart {hhmm(q["depart"])}</text>')
        y += 16
        changes = n_legs - 1
        out.append(f'<text x="614" y="{y}" font-size="11" fill="{MUTED}">{n_legs} leg{"s" if n_legs != 1 else ""}, '
                   f'{changes} change{"s" if changes != 1 else ""}, arrive {hhmm(ans["arrival"])}</text>')
        y += 26
    names = dict(canon["stops"])
    out.append(f'<text x="600" y="{y + 2}" font-size="10" fill="{MUTED}">Stops are named as in the network. Hub: {esc(names[canon["stops"][0][0]])}.</text>')
    out.append("</g>")
    return "".join(out)


def render(canon, journeys):
    pos, k = layout(canon)
    colour = colours_for(journeys)
    n = len(canon["stops"])
    width, height = 1200, TL_TOP + ROW_H * len(journeys) + 40
    head = (f'<text x="20" y="34" font-size="20" font-weight="bold" fill="{INK}">Four journeys on one bus network, planned by a stored Herd run</text>'
            f'<text x="20" y="56" font-size="12" fill="{MUTED}">Radial network, {n} stops, size S, seed 0. Every journey was checked '
            f'against the timetable before it was drawn.</text>')
    defs = ('<defs><pattern id="wait" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<rect width="6" height="6" fill="#f2f2f2"/><line x1="0" y1="0" x2="0" y2="6" stroke="#8a8a8a" stroke-width="2"/>'
            '</pattern></defs>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" font-family="{FONT}">\n'
            f'{defs}\n<rect width="100%" height="100%" fill="#ffffff"/>\n{head}\n'
            f'<text x="20" y="82" font-size="13" font-weight="bold" fill="{INK}">Stops and legs</text>\n'
            f'{map_svg(canon, journeys, pos, k, colour)}\n{legend_svg(canon, journeys, colour)}\n'
            f'{timeline_svg(journeys, colour)}\n</svg>\n')


def main():
    canon, journeys = build()
    out = HERE / "journey.svg"
    out.write_text(render(canon, journeys), encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} with {len(journeys)} journeys checked by the verifier")


if __name__ == "__main__":
    main()
