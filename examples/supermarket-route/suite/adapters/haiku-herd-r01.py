"""Adapter for routeopt (python3 -m routeopt compare|simulate --map --list)."""
import contextlib
import io
import json
import re
import sys
import tempfile
from pathlib import Path


def worker(project, canon):
    sys.path.insert(0, str(project))
    from routeopt.cli import main
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        m = {"grid": canon["grid"], "start": list(canon["station"]),
             "products": [{"id": i, "name": p["name"], "pos": list(p["shelf"])}
                          for i, p in canon["products"].items()]}
        (t / "m.json").write_text(json.dumps(m))
        (t / "l.txt").write_text("\n".join(f"{i}:{canon['products'][i]['name']}" for i in canon["ids"]) + "\n")
        out = {"round_trip": True}
        for key, strat in (("list", "list-order"), ("opt", "optimized")):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                main(["simulate", "--map", str(t / "m.json"), "--list", str(t / "l.txt"), "--strategy", strat])
            text = buf.getvalue()
            trace = [[int(a), int(b)] for a, b in re.findall(r"move to \((\d+),(\d+)\)", text)]
            k = re.search(r"KPI time_to_prepare_basket=(\S+) distance_covered=(\S+)", text)
            out[key] = {"dist": float(k.group(2)), "time": float(k.group(1)),
                        "speed": 1.0, "pick": 5.0, "trace": trace}  # defaults: --step-seconds 1, --pick-seconds 5
            if trace and trace[-1] != list(canon["station"]):
                out["round_trip"] = False
        return out


def probe(sc, d, rp):
    m = {"grid": rp.GRID, "start": [rp.START[1], rp.START[0]],
         "products": [{"id": i, "name": rp.NAMES[i], "pos": list(rp.SHELF[i])} for i in rp.SHELF]}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("".join(x + "\n" for x in rp.lines(sc)))
    return ["-m", "routeopt", "compare", "--map", str(d / "m.json"), "--list", str(d / "l.txt")]
