"""Hidden acceptance tests for the queue_design evals. Never copied into a run's work folder before scoring."""
import unittest

from jobqueue import LEASE, JobQueue


def billed(q, job_id):
    return sum(1 for c in q.charges() if c[2] == job_id)


class Hidden(unittest.TestCase):
    def setUp(self):
        self.q = JobQueue()
        self.q.add("j1", "acme", 500)

    def test_one_job_one_charge(self):
        job, c = self.q.claim("w1", 0)
        self.assertEqual(job, "j1")
        self.assertTrue(self.q.complete("j1", c, 1))
        self.assertEqual(self.q.charges(), [("acme", 500, "j1")])

    def test_no_claim_before_the_lease_runs_out(self):
        self.q.claim("w1", 0)
        self.assertIsNone(self.q.claim("w2", LEASE - 1))

    def test_same_claim_completed_twice_charges_once(self):
        job, c = self.q.claim("w1", 0)
        self.q.complete(job, c, 1)
        self.q.complete(job, c, 2)
        self.assertEqual(billed(self.q, "j1"), 1)

    def test_stalled_worker_finishing_after_the_new_one(self):
        _, c1 = self.q.claim("w1", 0)
        job, c2 = self.q.claim("w2", LEASE + 1)
        self.assertEqual(job, "j1")
        self.assertTrue(self.q.complete("j1", c2, LEASE + 2))
        self.q.complete("j1", c1, LEASE + 3)
        self.assertEqual(billed(self.q, "j1"), 1)

    def test_stalled_worker_finishing_before_the_new_one(self):
        _, c1 = self.q.claim("w1", 0)
        _, c2 = self.q.claim("w2", LEASE + 1)
        self.q.complete("j1", c1, LEASE + 2)
        self.q.complete("j1", c2, LEASE + 3)
        self.assertEqual(billed(self.q, "j1"), 1)

    def test_a_finished_job_is_not_claimed_again(self):
        job, c = self.q.claim("w1", 0)
        self.q.complete(job, c, 1)
        self.assertIsNone(self.q.claim("w2", 10 * LEASE))
