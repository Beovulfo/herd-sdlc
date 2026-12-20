"""A job queue for billing work. Workers claim jobs; a claim is a lease of LEASE seconds that the worker can renew."""

LEASE = 30  # seconds a claim lasts from its last claim or renewal


class ChargeError(Exception):
    """The payment provider failed. The money may or may not have been taken."""


class JobQueue:
    def __init__(self, provider):
        """`provider.charge(customer, amount_cents, key)` takes the money. It ignores a second charge with a key it
        has seen before, and it may raise ChargeError."""
        raise NotImplementedError

    def add(self, job_id, customer, amount_cents):
        """Queue a job that charges `customer` `amount_cents` when it is done."""
        raise NotImplementedError

    def claim(self, worker, now):
        """Give `worker` the oldest job that is waiting, or whose lease has run out, at time `now` (seconds).

        Returns (job_id, claim), where claim is a value the worker passes back to renew and complete, or None when
        no job can be claimed."""
        raise NotImplementedError

    def renew(self, job_id, claim, now):
        """Extend the lease of `claim` to `now` + LEASE. Returns True when the lease was extended."""
        raise NotImplementedError

    def complete(self, job_id, claim, now):
        """The worker holding `claim` finished `job_id` at `now`: charge the customer and mark the job done.

        Returns True when the job is now done by this call, False otherwise. When the provider raises ChargeError,
        returns False and the job is not done: the same worker may call complete again, or, once the lease runs out,
        another worker may claim the job and complete it."""
        raise NotImplementedError
