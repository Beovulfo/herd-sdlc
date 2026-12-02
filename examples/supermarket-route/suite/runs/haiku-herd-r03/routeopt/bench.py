"""Benchmark: optimized versus list-order route on fixed scenarios."""
from .gen import HAND_MAP, HAND_LIST, make_map, random_list, FAMILIES
from .sim import simulate

THRESHOLD = 30.0


def scenarios():
    """(name, map_text, list_text) for the hand case, a big store and 20 random stores."""
    out = [("hand", HAND_MAP, HAND_LIST)]
    m, items = make_map("aisles", 300, 300, seed=1, n_products=40)
    out.append(("aisles-300x300", m, random_list(items, 15, seed=1)))
    for i in range(20):
        fam = FAMILIES[i % len(FAMILIES)]
        m, items = make_map(fam, 60, 60, seed=100 + i, n_products=40)
        out.append((f"{fam}-60x60-seed{100 + i}", m, random_list(items, 15, seed=200 + i)))
    return out


def saving_of(summary):
    return float(summary[2].split(":", 1)[1].strip().rstrip("%"))


def run_benchmark():
    ok = True
    for name, m, lst in scenarios():
        _, summary = simulate(m, lst)
        s = saving_of(summary)
        if s <= THRESHOLD:
            ok = False
        print(f"{name}: {summary[0]} | {summary[1]} | {summary[2]}")
    return 0 if ok else 1
