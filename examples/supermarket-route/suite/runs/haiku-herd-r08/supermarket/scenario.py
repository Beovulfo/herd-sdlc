"""Read a supermarket scenario: the map, the products on it and the customer list.

Scenario file sections (any order, each at most once, blank lines ignored):

  GRID       rows of characters: # shelf or wall (blocked), . walkable,
             S start (required, once), E checkout (optional, once)
  EDGES      one edge per line: nodeA nodeB weight (graph map, instead of GRID)
  PRODUCTS   one product per line: id:short name@row,col   (grid map)
                                or id:short name@node      (graph map)
  LIST       the customer list: id:short name, one per line or comma separated

A --list file replaces the LIST section.
"""

import math
from dataclasses import dataclass, field

SECTIONS = ("GRID", "EDGES", "PRODUCTS", "LIST")
GRID_CHARS = "#.SE"


class ScenarioError(Exception):
    """An input the program refuses. str(error) is the one-line message for the user."""


@dataclass(frozen=True)
class Product:
    pid: str
    name: str
    where: object  # (row, col) on a grid, node name on a graph


@dataclass
class Scenario:
    kind: str  # "grid" or "graph"
    rows: list = field(default_factory=list)  # grid rows, as text
    edges: list = field(default_factory=list)  # (node_a, node_b, weight) of a graph
    nodes: set = field(default_factory=set)  # node names of a graph
    products: dict = field(default_factory=dict)  # pid -> Product, in map order
    requested: list = field(default_factory=list)  # Product objects, in the customer's order


def parse_scenario(text, list_text=None):
    """Parse the scenario text; list_text, when given, replaces the LIST section."""
    sections = {}
    current = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line in SECTIONS:
            if line in sections:
                raise ScenarioError(f"line {number}: section {line} is given twice")
            sections[line] = []
            current = line
            continue
        if current is None:
            raise ScenarioError(f"line {number}: text before the first section: {line!r}")
        sections[current].append((number, line))

    if ("GRID" in sections) == ("EDGES" in sections):
        raise ScenarioError("the scenario needs exactly one of the sections GRID or EDGES")
    if "GRID" in sections:
        scenario = _grid(sections["GRID"])
    else:
        scenario = _graph(sections["EDGES"])
    _products(scenario, sections.get("PRODUCTS", []))

    if list_text is not None:
        list_lines = [(n, line) for n, line in enumerate(list_text.splitlines(), 1) if line.strip()]
    elif "LIST" in sections:
        list_lines = sections["LIST"]
    else:
        raise ScenarioError("no LIST section and no --list file")
    scenario.requested = _requested(scenario, list_lines)
    return scenario


def _grid(lines):
    if not lines:
        raise ScenarioError("the GRID section is empty")
    rows = [line for _, line in lines]
    width = len(rows[0])
    for index, row in enumerate(rows, 1):
        if len(row) != width:
            raise ScenarioError(f"GRID row {index} has {len(row)} cells, row 1 has {width}")
        for col, ch in enumerate(row, 1):
            if ch not in GRID_CHARS:
                raise ScenarioError(f"GRID row {index}, cell {col}: unknown character {ch!r}")
    starts = sum(row.count("S") for row in rows)
    ends = sum(row.count("E") for row in rows)
    if starts == 0:
        raise ScenarioError("the GRID has no S (start) cell")
    if starts > 1:
        raise ScenarioError("the GRID has more than one S (start) cell")
    if ends > 1:
        raise ScenarioError("the GRID has more than one E (checkout) cell")
    return Scenario(kind="grid", rows=rows)


def _graph(lines):
    edges = []
    for number, line in lines:
        parts = line.split()
        if len(parts) != 3:
            raise ScenarioError(f"EDGES line {number}: expected 'nodeA nodeB weight'")
        try:
            weight = float(parts[2])
        except ValueError:
            raise ScenarioError(f"EDGES line {number}: weight {parts[2]!r} is not a number") from None
        if not math.isfinite(weight) or weight <= 0:
            raise ScenarioError(f"EDGES line {number}: weight must be a positive number")
        edges.append((parts[0], parts[1], weight))
    nodes = {a for a, _, _ in edges} | {b for _, b, _ in edges}
    if "S" not in nodes:
        raise ScenarioError("the EDGES have no S (start) node")
    return Scenario(kind="graph", edges=edges, nodes=nodes)


def _products(scenario, lines):
    for number, line in lines:
        if ":" not in line or "@" not in line:
            raise ScenarioError(f"PRODUCTS line {number}: expected 'id:short name@location'")
        pid, rest = line.split(":", 1)
        name, where_text = rest.rsplit("@", 1)
        pid, name, where_text = pid.strip(), name.strip(), where_text.strip()
        if not pid or not name or not where_text:
            raise ScenarioError(f"PRODUCTS line {number}: expected 'id:short name@location'")
        if scenario.kind == "grid":
            try:
                row_text, col_text = where_text.split(",")
                where = (int(row_text), int(col_text))
            except ValueError:
                raise ScenarioError(
                    f"PRODUCTS line {number}: location {where_text!r} is not 'row,col'"
                ) from None
        else:
            if where_text not in scenario.nodes:
                raise ScenarioError(f"PRODUCTS line {number}: node {where_text!r} is not in the EDGES")
            where = where_text
        product = Product(pid, name, where)
        old = scenario.products.get(pid)
        if old is None:
            scenario.products[pid] = product
        elif old != product:
            raise ScenarioError(f"product id {pid} is given twice with different data")


def _requested(scenario, list_lines):
    seen = set()
    requested = []
    for number, line in list_lines:
        for token in line.split(","):
            token = token.strip()
            if not token:
                continue
            pid, _, name = token.partition(":")
            pid, name = pid.strip(), name.strip()
            product = scenario.products.get(pid)
            if product is None:
                raise ScenarioError(f"list line {number}: unknown product id {pid!r}")
            if name and name != product.name:
                raise ScenarioError(
                    f"product {pid} is {product.name!r} on the map but {name!r} in the list"
                )
            if pid in seen:
                raise ScenarioError(f"product {pid} is listed twice")
            seen.add(pid)
            requested.append(product)
    if not requested:
        raise ScenarioError("the customer list is empty")
    return requested
