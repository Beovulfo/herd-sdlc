"""Command line: generate | list | run | bench."""
import argparse
import random
import statistics
import sys
import time

from .layouts import LAYOUTS, generate_store, random_list
from .planner import RoutingContext, plan_route
from .replay import write_html
from .sim import Params, compare, simulate, state_at, timeline
from .store import Store, StoreError, parse_shopping_list

TARGET = 0.30


def _params(a):
    return Params(speed_mps=a.speed, pick_s=a.pick_time)


def cmd_generate(a):
    s = generate_store(a.layout, a.width, a.height, a.products, a.seed, a.cell_m)
    s.save(a.out)
    print(f"{a.out}: {s.name}, {s.w}x{s.h} cells ({s.w * s.cell_m:.0f}x{s.h * s.cell_m:.0f} m), "
          f"{len(s.products)} products")


def cmd_list(a):
    s = Store.load(a.store)
    text = "".join(f"{p.id}:{p.name}\n" for p in random_list(s, a.n, a.seed))
    open(a.out, "w").write(text)
    print(f"{a.out}: {a.n} items")


def _plan_both(store, products, a):
    ctx = RoutingContext(store, products)
    t0 = time.monotonic()
    opt = plan_route(ctx, "optimized", a.time_limit, a.seed)
    solve_s = time.monotonic() - t0
    return plan_route(ctx, "list"), opt, solve_s


def cmd_run(a):
    store = Store.load(a.store)
    products, warns = parse_shopping_list(open(a.list).read(), store)
    for w in warns:
        print("warning:", w, file=sys.stderr)
    if not products:
        sys.exit("shopping list is empty")
    P = _params(a)
    base, opt, solve_s = _plan_both(store, products, a)
    btl, otl = timeline(store, base, P), timeline(store, opt, P)
    n = len(products)
    print(f"{store.name}: {n} items, route planned in {solve_s:.2f}s\n")
    if a.steps:                       # event-by-event trace of both pickers
        for label, plan in (("LIST-ORDER", base), ("OPTIMIZED", opt)):
            print(f"--- {label} ---")
            for e in simulate(store, plan, P):
                if e.kind == "move" and not a.every_step:
                    continue
                what = {"start": "enter store", "move": "walk", "done": "basket ready"}.get(
                    e.kind, f"PICK {e.product} {store.products.get(e.product).name if e.product else ''}")
                print(f"t={e.t:7.1f}s  dist={e.dist_m:7.1f}m  picked={e.picked:>3}/{n}  "
                      f"@({e.x:>3},{e.y:>3})  {what}")
            print()
    if a.live:                         # both pickers side by side on one clock
        T = max(btl[-1].t, otl[-1].t)
        dt = T / a.frames
        tty = sys.stdout.isatty()
        for k in range(a.frames + 1):
            t = k * dt
            lb, lo = state_at(btl, t), state_at(otl, t)
            line = (f"t={t:7.1f}s | LIST {lb.dist_m:7.1f}m {lb.picked:>3}/{n} "
                    f"| OPT {lo.dist_m:7.1f}m {lo.picked:>3}/{n}"
                    f"{' (done)' if t >= otl[-1].t else ''}")
            print("\r" + line if tty else line, end="" if tty else "\n", flush=True)
            if a.realtime:
                time.sleep(dt / a.realtime)
        print()
    c = compare(btl, otl)
    print(f"{'':22}{'list order':>12}{'optimized':>12}{'saving':>9}")
    print(f"{'time-to-prepare':22}{c.base_time / 60:>10.1f}min{c.opt_time / 60:>10.1f}min{c.time_saving:>8.1%}")
    print(f"{'distance-covered':22}{btl[-1].dist_m:>11.0f}m{otl[-1].dist_m:>11.0f}m{c.dist_saving:>8.1%}")
    ok = c.time_saving > TARGET
    print(f"\ntarget >{TARGET:.0%} time saving: {'ACHIEVED' if ok else 'NOT reached'}")
    if a.html:
        stops = [list(c_) for c_ in opt.pick_cells]
        write_html(a.html, store, btl, otl, stops, f"{store.name} — {n} items")
        print(f"replay written to {a.html} (open in a browser)")
    return 0 if ok else 1


def cmd_bench(a):
    P = _params(a)
    sizes = [int(x) for x in a.sizes.split(",")]
    rows, allsav = [], []
    print(f"{'layout':10}{'items':>6}{'trials':>7}{'mean':>8}{'p10':>8}{'min':>8}{'>30%':>7}{'avg plan s':>12}")
    for layout in LAYOUTS:
        for n in sizes:
            sav, secs = [], 0.0
            for i in range(a.trials):
                store = generate_store(layout, a.width, a.height, 400, seed=i // 5)
                prods = random_list(store, n, seed=1000 + i)   # random order vs. the layout
                t0 = time.monotonic()
                ctx = RoutingContext(store, prods)
                opt = plan_route(ctx, "optimized", a.time_limit, i)
                secs += time.monotonic() - t0
                c = compare(timeline(store, plan_route(ctx, "list"), P), timeline(store, opt, P))
                sav.append(c.time_saving)
            allsav += sav
            sav.sort()
            print(f"{layout:10}{n:>6}{a.trials:>7}{statistics.mean(sav):>8.1%}"
                  f"{sav[len(sav) // 10]:>8.1%}{sav[0]:>8.1%}"
                  f"{sum(s > TARGET for s in sav) / len(sav):>7.0%}{secs / a.trials:>12.2f}")
    print(f"\noverall mean time saving {statistics.mean(allsav):.1%} over {len(allsav)} baskets "
          f"(speed {P.speed_mps} m/s, {P.pick_s}s per pick)")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="routeopt", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--speed", type=float, default=1.3, help="walking speed m/s")
        p.add_argument("--pick-time", type=float, default=8.0, help="seconds per item picked")
        p.add_argument("--time-limit", type=float, default=1.0, help="solver seconds (large lists)")
        p.add_argument("--seed", type=int, default=0)

    g = sub.add_parser("generate", help="make a synthetic store map")
    g.add_argument("--layout", choices=LAYOUTS, default="aisles")
    g.add_argument("--width", type=int, default=160)
    g.add_argument("--height", type=int, default=100)
    g.add_argument("--products", type=int, default=500)
    g.add_argument("--cell-m", type=float, default=0.5)
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("-o", "--out", default="store.json")
    g.set_defaults(fn=cmd_generate)

    l = sub.add_parser("list", help="make a random shopping list for a store")
    l.add_argument("--store", required=True)
    l.add_argument("-n", type=int, default=25)
    l.add_argument("--seed", type=int, default=0)
    l.add_argument("-o", "--out", default="list.txt")
    l.set_defaults(fn=cmd_list)

    r = sub.add_parser("run", help="optimise + simulate + compare")
    r.add_argument("--store", required=True)
    r.add_argument("--list", required=True, help="text file, one 'id:short name' per line")
    r.add_argument("--steps", action="store_true", help="print each pick event of both routes")
    r.add_argument("--every-step", action="store_true", help="with --steps: also every cell move")
    r.add_argument("--live", action="store_true", help="side-by-side KPI ticker on one clock")
    r.add_argument("--frames", type=int, default=40, help="ticker lines")
    r.add_argument("--realtime", type=float, default=0, help="ticker speed-up vs real time (0=instant)")
    r.add_argument("--html", help="write an animated HTML replay")
    common(r)
    r.set_defaults(fn=cmd_run)

    b = sub.add_parser("bench", help="savings over many random baskets/layouts")
    b.add_argument("--trials", type=int, default=20)
    b.add_argument("--sizes", default="5,10,20,40")
    b.add_argument("--width", type=int, default=160)
    b.add_argument("--height", type=int, default=100)
    common(b)
    b.set_defaults(fn=cmd_bench)

    a = ap.parse_args(argv)
    try:
        return a.fn(a) or 0
    except (StoreError, OSError, ValueError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    sys.exit(main())
