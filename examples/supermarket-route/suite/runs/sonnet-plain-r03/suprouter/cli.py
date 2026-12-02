import argparse
import json
import statistics
import sys
import time

from .generator import generate_store, random_list, LAYOUTS
from .grid import load_map, parse_shopping_list
from .optimizer import optimize, list_order_plan
from .report import ascii_route, html_replay
from .simulator import simulate, compare, summary


def _kpi_block(s):
    o, b = s["optimized"], s["list_order"]
    f = lambda t: f"{int(t // 60)}m{int(t % 60):02d}s"
    return (f"\n{'KPI':26}{'list-order':>14}{'optimized':>14}{'saving':>10}\n"
            f"{'time-to-prepare-basket':26}{f(b['time_s']):>14}{f(o['time_s']):>14}{s['time_saving_pct']:>9.1f}%\n"
            f"{'distance-covered':26}{b['distance_m']:>12.0f} m{o['distance_m']:>12.0f} m{s['distance_saving_pct']:>9.1f}%\n"
            f"target >30% time saving: {'PASS' if s['meets_30pct_target'] else 'NOT MET'}")


def cmd_generate(a):
    st = generate_store(a.layout, a.width, a.height, a.products, a.seed, a.cell_m)
    with open(a.out, "w") as f:
        json.dump(st.to_json(), f)
    print(f"wrote {a.out}: {st.name}, {len(st.products)} products")
    if a.list_out:
        items = random_list(st, a.list_size, a.seed + 1)
        with open(a.list_out, "w") as f:
            f.write("\n".join(f"{i}:{n}" for i, n in items) + "\n")
        print(f"wrote {a.list_out}: {len(items)} items")


def cmd_route(a):
    st = load_map(a.map)
    with open(a.list) as f:
        items = parse_shopping_list(f.read(), st)
    t0 = time.time()
    opt = optimize(st, items, a.time_limit, a.seed)
    print(f"{st.name}: {st.W}x{st.H} cells, {len(items)} items, optimized in {time.time() - t0:.1f}s")
    base = list_order_plan(st, items)
    to, tb = simulate(st, opt, a.walk_speed, a.pick_time), simulate(st, base, a.walk_speed, a.pick_time)
    if not a.quiet:
        s = compare(st, to, tb, a.tick, a.live, a.speedup)
    else:
        s = summary(to, tb)
    print(_kpi_block(s))
    print("\npick order:", " -> ".join(f"{p.id}:{p.name}" for p, _ in opt.stops))
    if a.ascii:
        print("\noptimized route (S entrance, C checkout, digits = pick order, o = shelf item):")
        print(ascii_route(st, to))
    if a.html:
        html_replay(st, to, tb, a.walk_speed, a.pick_time, a.html)
        print(f"\nopen {a.html} in a browser for the animated replay")
    if a.json:
        with open(a.json, "w") as f:
            json.dump(s, f, indent=2)


def cmd_benchmark(a):
    allsav, rows = [], []
    for layout in LAYOUTS:
        for ms in range(a.maps):
            st = generate_store(layout, a.width, a.height, a.products, 100 + ms)
            for n in a.sizes:
                sv = []
                for k in range(a.lists):
                    items = random_list(st, n, 1000 * ms + k)
                    to = simulate(st, optimize(st, items, a.time_limit, k), a.walk_speed, a.pick_time)
                    tb = simulate(st, list_order_plan(st, items), a.walk_speed, a.pick_time)
                    sv.append(summary(to, tb))
                ts = [s["time_saving_pct"] for s in sv]
                ds = [s["distance_saving_pct"] for s in sv]
                rows.append((layout, ms, n, statistics.mean(ts), min(ts), statistics.mean(ds)))
                allsav += ts
    print(f"{'layout':9}{'map':>4}{'items':>6}{'mean time sav%':>16}{'worst%':>9}{'mean dist sav%':>16}")
    for r in rows:
        print(f"{r[0]:9}{r[1]:>4}{r[2]:>6}{r[3]:>16.1f}{r[4]:>9.1f}{r[5]:>16.1f}")
    ok = sum(s > 30 for s in allsav)
    print(f"\n{len(allsav)} simulated baskets: mean time saving {statistics.mean(allsav):.1f}%, "
          f"min {min(allsav):.1f}%, {ok}/{len(allsav)} above 30%")


def main(argv=None):
    p = argparse.ArgumentParser(prog="suprouter", description="Supermarket picking-route optimizer")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="create a synthetic store (+ sample shopping list)")
    g.add_argument("--layout", choices=list(LAYOUTS), default="aisles")
    g.add_argument("--width", type=int, default=60); g.add_argument("--height", type=int, default=40)
    g.add_argument("--products", type=int, default=300); g.add_argument("--seed", type=int, default=0)
    g.add_argument("--cell-m", type=float, default=1.0)
    g.add_argument("--out", default="store.json")
    g.add_argument("--list-out"); g.add_argument("--list-size", type=int, default=25)
    g.set_defaults(fn=cmd_generate)

    def sim_args(q):
        q.add_argument("--walk-speed", type=float, default=1.2, help="m/s (default 1.2)")
        q.add_argument("--pick-time", type=float, default=8.0, help="seconds per item (default 8)")
        q.add_argument("--time-limit", type=float, default=3.0, help="optimizer budget, s")
    r = sub.add_parser("route", help="optimize + simulate + compare with list order")
    r.add_argument("--map", required=True); r.add_argument("--list", required=True)
    sim_args(r)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--live", action="store_true", help="pace the replay in real time")
    r.add_argument("--speedup", type=float, default=60.0, help="live replay speed factor")
    r.add_argument("--tick", type=float, default=60.0, help="KPI print interval, sim seconds")
    r.add_argument("--quiet", action="store_true", help="skip the step log")
    r.add_argument("--ascii", action="store_true"); r.add_argument("--html"); r.add_argument("--json")
    r.set_defaults(fn=cmd_route)
    b = sub.add_parser("benchmark", help="many random stores/lists: is saving >30%?")
    b.add_argument("--width", type=int, default=60); b.add_argument("--height", type=int, default=40)
    b.add_argument("--products", type=int, default=300)
    b.add_argument("--maps", type=int, default=2); b.add_argument("--lists", type=int, default=5)
    b.add_argument("--sizes", type=int, nargs="+", default=[5, 15, 40])
    sim_args(b)
    b.set_defaults(fn=cmd_benchmark, time_limit=1.0)
    a = p.parse_args(argv)
    try:
        a.fn(a)
    except Exception as e:  # clean message for map/list errors
        if type(e).__name__ == "MapError":
            sys.exit(f"error: {e}")
        raise


if __name__ == "__main__":
    main()
