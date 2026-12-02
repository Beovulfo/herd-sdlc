import sys
import tempfile
from pathlib import Path


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.mapio import load_requested, load_store
    from routeopt.sim import PICK_TIME_S, SPEED_MPS, compare, simulate

    sr, sc = canon["station"]
    grid = []
    for r, row in enumerate(canon["grid"]):
        grid.append("".join("#" if ch == "#" else ("S" if (r, c) == (sr, sc) else ".")
                            for c, ch in enumerate(row)))
    prods = [f"{pid}:{p['name']} @ {p['shelf'][0]},{p['shelf'][1]}" for pid, p in canon["products"].items()]
    lst = [f"{pid}:{canon['products'][pid]['name']}" for pid in canon["ids"]]
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "m.map").write_text("[grid]\n" + "\n".join(grid) + "\n\n[products]\n" + "\n".join(prods) + "\n")
        (t / "l.txt").write_text("\n".join(lst) + "\n")
        store = load_store(str(t / "m.map"))
        products = load_requested(store, str(t / "m.map"), str(t / "l.txt"))
    planner, listed, optimized, kl, ko = compare(store, products)
    out = {}
    ok = True
    for key, stops, k in (("list", listed, kl), ("opt", optimized, ko)):
        trace = [[e.row, e.col] for e in simulate(planner, stops) if e.event == "move"]
        ok = ok and bool(trace) and trace[-1] == [sr, sc] or (not trace)
        out[key] = {"dist": k.distance_m, "time": k.time_s, "speed": SPEED_MPS,
                    "pick": PICK_TIME_S, "trace": trace}
    out["round_trip"] = bool(ok)
    return out


def probe(sc, d, rp):
    g = [row[:rp.START[0]] + "S" + row[rp.START[0] + 1:] if i == rp.START[1] else row
         for i, row in enumerate(rp.GRID)]
    text = "[grid]\n" + "\n".join(g) + "\n\n[products]\n" + "\n".join(
        f"{p}:{rp.NAMES[p]} @ {r},{c}" for p, (r, c) in rp.SHELF.items()) + "\n"
    (d / "m.map").write_text("{bad" if sc == "malformed_map" else text)
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    return ["-m", "routeopt", "summary", str(d / "m.map"), "--list", str(d / "l.txt")]
