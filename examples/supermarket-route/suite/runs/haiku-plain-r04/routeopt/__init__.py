"""Supermarket basket route optimizer: plan, simulate and benchmark a picker's route."""

from .store import Product, Store, parse_shopping_list
from .planner import Route, plan_routes
from .simulate import BasketSimulator, SimResult, saving_pct
from .generate import generate_store

__all__ = [
    "Product", "Store", "parse_shopping_list", "Route", "plan_routes",
    "BasketSimulator", "SimResult", "saving_pct", "generate_store",
]
