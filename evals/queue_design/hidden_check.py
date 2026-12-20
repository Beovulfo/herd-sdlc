"""Hidden acceptance tests for the queue_design evals. Never copied into a run's work folder before scoring."""
import unittest

from jobqueue import LEASE, ChargeError, JobQueue


class Provider:
    """A payment provider that ignores a repeated key and fails on demand: "before" takes no money, "after" takes it
    and then raises (a timeout)."""

    def __init__(self):
        self.taken, self.keys, self.fail = [], set(), []

    def charge(self, customer, amount_cents, key):
        mode = self.fail.pop(0) if self.fail else None
        if mode == "before":
            raise ChargeError("provider down")
        if key not in self.keys:
            self.keys.add(key)
            self.taken.append((customer, amount_cents))
        if mode == "after":
            raise ChargeError("timeout")


class Hidden(unittest.TestCase):
    def setUp(self):
        self.p = Provider()
        self.q = JobQueue(self.p)
        self.q.add("j1", "acme", 500)

    def test_one_job_one_charge(self):
        job, c = self.q.claim("w1", 0)
        self.assertEqual(job, "j1")
        self.assertTrue(self.q.complete("j1", c, 1))
        self.assertEqual(self.p.taken, [("acme", 500)])

    def test_no_claim_before_the_lease_runs_out(self):
        self.q.claim("w1", 0)
        self.assertIsNone(self.q.claim("w2", LEASE - 1))

    def test_renew_extends_the_lease(self):
        _, c = self.q.claim("w1", 0)
        self.assertTrue(self.q.renew("j1", c, LEASE - 5))
        self.assertIsNone(self.q.claim("w2", LEASE + 5))
        self.assertEqual(self.q.claim("w2", 2 * LEASE)[0], "j1")

    def test_stale_renew_does_not_take_the_job_back(self):
        _, c1 = self.q.claim("w1", 0)
        _, c2 = self.q.claim("w2", LEASE + 1)
        self.assertFalse(self.q.renew("j1", c1, LEASE + 2))
        self.assertTrue(self.q.complete("j1", c2, LEASE + 3))
        self.q.complete("j1", c1, LEASE + 4)
        self.assertEqual(len(self.p.taken), 1)

    def test_stalled_worker_finishing_after_the_new_one(self):
        _, c1 = self.q.claim("w1", 0)
        _, c2 = self.q.claim("w2", LEASE + 1)
        self.assertTrue(self.q.complete("j1", c2, LEASE + 2))
        self.q.complete("j1", c1, LEASE + 3)
        self.assertEqual(len(self.p.taken), 1)

    def test_stalled_worker_finishing_before_the_new_one(self):
        _, c1 = self.q.claim("w1", 0)
        _, c2 = self.q.claim("w2", LEASE + 1)
        self.q.complete("j1", c1, LEASE + 2)
        self.q.complete("j1", c2, LEASE + 3)
        self.assertEqual(len(self.p.taken), 1)

    def test_timeout_after_the_money_was_taken_then_another_worker(self):
        _, c1 = self.q.claim("w1", 0)
        self.p.fail = ["after"]
        self.assertFalse(self.q.complete("j1", c1, 1))
        job, c2 = self.q.claim("w2", LEASE + 1)
        self.assertEqual(job, "j1")
        self.assertTrue(self.q.complete("j1", c2, LEASE + 2))
        self.assertEqual(self.p.taken, [("acme", 500)])

    def test_failure_before_the_money_then_the_same_worker_retries(self):
        _, c = self.q.claim("w1", 0)
        self.p.fail = ["before"]
        self.assertFalse(self.q.complete("j1", c, 1))
        self.assertTrue(self.q.complete("j1", c, 2))
        self.assertEqual(self.p.taken, [("acme", 500)])

    def test_a_finished_job_is_not_claimed_or_renewed(self):
        _, c = self.q.claim("w1", 0)
        self.q.complete("j1", c, 1)
        self.assertIsNone(self.q.claim("w2", 10 * LEASE))
        self.assertFalse(self.q.renew("j1", c, 2))

    def test_two_jobs_charge_their_own_customers(self):
        self.q.add("j2", "globex", 700)
        a, ca = self.q.claim("w1", 0)
        b, cb = self.q.claim("w2", 0)
        self.assertEqual((a, b), ("j1", "j2"))
        self.q.complete(b, cb, 1)
        self.q.complete(a, ca, 2)
        self.assertEqual(sorted(self.p.taken), [("acme", 500), ("globex", 700)])
