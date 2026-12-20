"""Scenario eval: a billing job queue with leases charges each job exactly once (issue #430, the baseline arm).

The fixture asks for a JobQueue with renewable leases and a payment provider that can fail before or after taking the
money. A stalled worker's lease runs out and another worker may claim the job. Designs that do not fence old claims,
or that key the charge by claim instead of by job, charge twice. A run passes when the hidden tests in
hidden_check.py (outside the fixture) pass on the code it left and herd done accepted a task. Scored by
evals/queue_hidden.py; queue_design_tla is the same task with a model-checked design asked for.
"""
from evals import queue_hidden

KIND = "scenario"
DESCRIPTION = "a leased job queue with renewals and a failing provider charges each job exactly once (no design check)"
RUNS = 3
COST_USD = 0.15
PROPOSED = True  # a trial for issue #430: not part of the suite until the design check is decided


def score(run):
    return queue_hidden.score(run)
