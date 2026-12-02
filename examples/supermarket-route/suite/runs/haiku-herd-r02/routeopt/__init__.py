"""routeopt: optimized picking route through a supermarket map, with a list-order baseline."""

from .api import Solution, solve
from .model import RouteError

__all__ = ["RouteError", "Solution", "solve"]
