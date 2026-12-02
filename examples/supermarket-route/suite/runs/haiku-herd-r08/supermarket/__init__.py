"""Route optimizer for a supermarket picker: plans and simulates the basket route.

Modules:
  scenario.py  reads the map (GRID or EDGES), the products and the customer list
  network.py   builds the walkable network and finds where each product can be picked
  routing.py   shortest walks on the network, with a cache per start node
  planner.py   pickup order: exact up to 12 products, heuristic beyond
  simulate.py  step-by-step simulation with running KPIs
  api.py       load a scenario and run one or both strategies
  cli.py       command line: python3 -m supermarket.cli SCENARIO
"""
