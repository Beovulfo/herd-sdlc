import sys


def _map_text(grid, station, products):
    g = [["#" if ch == "#" else "." for ch in row] for row in grid]
    g[station[0]][station[1]] = "S"
    out = ["GRID"] + ["".join(r) for r in g] + ["END", "PRODUCTS"]
    for pid, (name, (r, c)) in products.items():
        out.append("%s:%s @ %d,%d" % (pid, name, r, c))
    return "\n".join(out) + "\n"


def worker(project, canon):
    sys.path.insert(0, str(project))
    from router.plan import plan_routes
    from router.simulate import PICK_SECONDS, STEP_SECONDS, simulate
    from router.store import build_store

    prods = {p: (v["name"], tuple(v["shelf"])) for p, v in canon["products"].items()}
    ids = canon["ids"]
    list_text = "\n".join("%s:%s" % (i, prods[i][0]) for i in ids) + "\n"
    store = build_store(_map_text(canon["grid"], canon["station"], prods), list_text)
    opt, base = plan_routes(store)
    res = {"round_trip": True}
    for key, route in (("list", base), ("opt", opt)):
        last, trace, cur = None, [], store.station
        for last in simulate(route.units()):
            cur = last.cell
            if last.kind == "move":
                trace.append(list(store.rc(last.cell)))
        if cur != store.station:
            res["round_trip"] = False
        res[key] = {"dist": last.distance if last else 0, "time": last.time if last else 0,
                    "speed": 1 / STEP_SECONDS, "pick": PICK_SECONDS, "trace": trace}
    return res


def probe(sc, d, rp):
    g = [list(r) for r in rp.GRID]
    g[rp.START[1]][rp.START[0]] = "S"
    text = "GRID\n" + "\n".join("".join(r) for r in g) + "\nEND\nPRODUCTS\n"
    for p, (r, c) in rp.SHELF.items():
        text += "%s:%s @ %d,%d\n" % (p, rp.NAMES[p], r, c)
    (d / "m.txt").write_text("{bad" if sc == "malformed_map" else text)
    (d / "l.txt").write_text("".join(x + "\n" for x in rp.lines(sc)))
    return ["-m", "router", "--map", str(d / "m.txt"), "--list", str(d / "l.txt")]
