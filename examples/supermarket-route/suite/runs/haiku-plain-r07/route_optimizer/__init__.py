"""Supermarket route optimiser: shortest basket-picking route vs. list order."""
from .pipeline import TARGET_TIME_SAVING_PCT, Comparison, compare_routes
from .routing import distance_matrix, held_karp, heuristic_route, optimal_order
from .simulator import RunResult, SimParams, Snapshot, Stop, iter_simulation, run_simulation
from .store import Product, StoreMap, load_store, parse_shopping_list, store_from_dict

__all__ = [
    "TARGET_TIME_SAVING_PCT", "Comparison", "compare_routes", "distance_matrix", "held_karp",
    "heuristic_route", "optimal_order", "RunResult", "SimParams", "Snapshot", "Stop",
    "iter_simulation", "run_simulation", "Product", "StoreMap", "load_store",
    "parse_shopping_list", "store_from_dict",
]
