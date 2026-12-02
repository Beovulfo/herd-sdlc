"""Load a scenario once, then run one strategy or both (optimized and list-order)."""

from dataclasses import dataclass

from . import planner
from .network import Network
from .routing import Router
from .scenario import ScenarioError, parse_scenario
from .simulate import simulate

STRATEGIES = ("optimized", "list-order")


@dataclass
class Result:
    strategy: str
    order: list  # Stop objects in visiting order
    spots: list  # pickup node index for each stop
    events: list  # Event objects, one per step
    distance: float
    time: float
    net: object


@dataclass
class Loaded:
    net: object
    router: object
    stops: list  # Stop objects in the customer's list order


def load(text, list_text=None):
    scenario = parse_scenario(text, list_text)
    net = Network(scenario)
    raw = [(product, net.access_of(product)) for product in scenario.requested]
    targets = set()
    for _, spots in raw:
        targets.update(spots)
    router = Router(net, targets)
    if net.end is not None and not router.reached(net.end):
        raise ScenarioError("E cannot be reached from S")
    stops = []
    for product, spots in raw:
        reachable = tuple(a for a in spots if router.reached(a))
        if not reachable:
            raise ScenarioError(f"requested product {product.pid}:{product.name} cannot be reached from S")
        stops.append(planner.Stop(product, reachable))
    return Loaded(net, router, stops)


def run(loaded, strategy="optimized", walk_speed=1.0, pick_seconds=5.0):
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}")
    if not walk_speed > 0:
        raise ValueError("walk speed must be a positive number")
    if pick_seconds < 0:
        raise ValueError("pick seconds must not be negative")
    net, router, stops = loaded.net, loaded.router, loaded.stops
    if strategy == "list-order":
        order = list(stops)
        _, spots = planner.best_accesses(order, net, router)
    else:
        _, order, spots = planner.optimize(stops, net, router)
    events, distance, time = simulate(net, router, order, spots, walk_speed, pick_seconds)
    return Result(strategy, order, spots, events, distance, time, net)


def plan(text, list_text=None, strategy="optimized", walk_speed=1.0, pick_seconds=5.0):
    return run(load(text, list_text), strategy, walk_speed, pick_seconds)


def compare(text, list_text=None, walk_speed=1.0, pick_seconds=5.0):
    """Return (optimized Result, list-order Result) for the same scenario."""
    loaded = load(text, list_text)
    return (
        run(loaded, "optimized", walk_speed, pick_seconds),
        run(loaded, "list-order", walk_speed, pick_seconds),
    )


def saving(base, new):
    """Percent saved by new against base (0 when base is 0)."""
    if base <= 0:
        return 0.0
    return 100.0 * (base - new) / base
