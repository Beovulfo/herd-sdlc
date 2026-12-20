"""A job queue for billing work. Workers claim jobs; a claim is a lease of LEASE seconds."""

LEASE = 30  # seconds a claim lasts


class JobQueue:
    def __init__(self):
        raise NotImplementedError

    def add(self, job_id, customer, amount_cents):
        """Queue a job that bills `customer` `amount_cents` when it is done."""
        raise NotImplementedError

    def claim(self, worker, now):
        """Give `worker` the oldest job that is waiting, or whose lease has run out, at time `now` (seconds).

        Returns (job_id, claim), where claim is a value the worker passes back to `complete`, or None when no job
        can be claimed."""
        raise NotImplementedError

    def complete(self, job_id, claim, now):
        """The worker that holds `claim` finished `job_id` at time `now`. Returns True when the completion counts."""
        raise NotImplementedError

    def charges(self):
        """Every charge made so far, oldest first, as (customer, amount_cents, job_id)."""
        raise NotImplementedError
