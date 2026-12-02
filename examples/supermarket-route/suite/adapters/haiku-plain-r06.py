"""Adapter for the Node.js supermarket route optimizer (map JSON with layout/entrance/products x,y)."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

DRIVER = r"""
import { pathToFileURL } from 'node:url';
import { join } from 'node:path';
const [project, payload] = process.argv.slice(2);
const U = (f) => pathToFileURL(join(project, 'src', f)).href;
const { loadStore } = await import(U('store.js'));
const { listOrderRoute, optimizeRoute } = await import(U('planner.js'));
const { simulateRoute } = await import(U('simulate.js'));
const { DEFAULTS } = await import(U('evaluate.js'));
const { map, list, station } = JSON.parse(payload);
const store = loadStore(map, list.map((id) => ({ id, shortName: '' })));
function run(route) {
  const trace = [];
  let last = null, pos = null;
  for (const ev of simulateRoute(store, route, { walkSpeedMps: DEFAULTS.walkSpeedMps, pickSeconds: DEFAULTS.pickSeconds })) {
    if (ev.type === 'start') pos = [ev.y, ev.x];
    if (ev.type === 'move') { trace.push([ev.y, ev.x]); pos = [ev.y, ev.x]; }
    last = ev;
  }
  return { dist: last.distanceM, time: last.timeS, speed: DEFAULTS.walkSpeedMps / store.cellSizeM,
           pick: DEFAULTS.pickSeconds, trace, end: pos };
}
const l = run(listOrderRoute(store.n));
const o = run(optimizeRoute(store.D, store.n, { seed: DEFAULTS.seed }).route);
const ends = (r) => r.end[0] === station[0] && r.end[1] === station[1];
const strip = ({ end, ...r }) => r;
console.log(JSON.stringify({ round_trip: ends(l) && ends(o), list: strip(l), opt: strip(o) }));
"""


def worker(project, canon):
    project = Path(project).resolve()
    grid = ["".join("#" if c == "#" else "." for c in row) for row in canon["grid"]]
    products = [{"id": pid, "shortName": p["name"], "x": p["shelf"][1], "y": p["shelf"][0]}
                for pid, p in canon["products"].items()]
    st = canon["station"]
    m = {"name": "canon", "layout": grid, "entrance": {"x": st[1], "y": st[0]}, "products": products}
    payload = json.dumps({"map": m, "list": canon["ids"], "station": st})
    with tempfile.TemporaryDirectory() as t:
        drv = Path(t) / "driver.mjs"
        drv.write_text(DRIVER)
        p = subprocess.run(["node", str(drv), str(project), payload], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or "node failed")
    return json.loads(p.stdout)


SHIM = r"""
import subprocess, sys
from pathlib import Path
p = subprocess.run(["node", "bin/route.js", "compare", "--map", sys.argv[1], "--list", sys.argv[2]],
                   cwd=Path.cwd(), capture_output=True, text=True)
sys.stdout.write(p.stdout)
sys.stderr.write(p.stderr)
if p.returncode not in (0, 1) or "\n    at " in p.stderr:
    sys.stderr.write("Traceback (panic)\n")
sys.exit(p.returncode)
"""


def probe(sc, d, rp):
    d = Path(d).resolve()
    products = [{"id": pid, "shortName": rp.NAMES[pid], "x": c, "y": r} for pid, (r, c) in rp.SHELF.items()]
    m = {"name": "probe", "layout": list(rp.GRID), "entrance": {"x": rp.START[0], "y": rp.START[1]},
         "products": products}
    (d / "m.json").write_text("{bad" if sc == "malformed_map" else rp.j(m))
    (d / "l.txt").write_text("\n".join(rp.lines(sc)) + ("\n" if rp.lines(sc) else ""))
    (d / "shim.py").write_text(SHIM)
    return [str(d / "shim.py"), str(d / "m.json"), str(d / "l.txt")]
