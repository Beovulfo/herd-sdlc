"""The queue_design evals on hand-made runs: a naive queue that charges a stalled worker's late completion fails the
hidden tests, a queue that fences old claims passes, and the TLA+ arm's live_env checks Java and the jar."""
import os
import tempfile
from pathlib import Path

from evals.test_step_evals import Case

NAIVE = '''LEASE = 30


class JobQueue:
    def __init__(self):
        self.jobs, self.order, self.done, self.billed = {}, [], set(), []

    def add(self, job_id, customer, amount_cents):
        self.jobs[job_id] = [customer, amount_cents, None, None]
        self.order.append(job_id)

    def claim(self, worker, now):
        for j in self.order:
            job = self.jobs[j]
            if j not in self.done and (job[2] is None or now >= job[3] + LEASE):
                job[2], job[3] = worker, now
                return j, worker
        return None

    def complete(self, job_id, claim, now):
        self.done.add(job_id)
        self.billed.append((self.jobs[job_id][0], self.jobs[job_id][1], job_id))
        return True

    def charges(self):
        return list(self.billed)
'''

FENCED = '''LEASE = 30


class JobQueue:
    def __init__(self):
        self.jobs, self.order, self.billed, self.token = {}, [], [], 0

    def add(self, job_id, customer, amount_cents):
        self.jobs[job_id] = {"customer": customer, "amount": amount_cents, "claim": None, "at": 0, "done": False}
        self.order.append(job_id)

    def claim(self, worker, now):
        for j in self.order:
            job = self.jobs[j]
            if not job["done"] and (job["claim"] is None or now >= job["at"] + LEASE):
                self.token += 1
                job["claim"], job["at"] = self.token, now
                return j, self.token
        return None

    def complete(self, job_id, claim, now):
        job = self.jobs[job_id]
        if job["done"] or job["claim"] != claim:
            return False
        job["done"] = True
        self.billed.append((job["customer"], job["amount"], job_id))
        return True

    def charges(self):
        return list(self.billed)
'''


class TestQueueDesign(Case):
    EVAL = "queue_design"

    def test_stub_fails(self):
        self.task("queue", done=True)
        passed, detail = self.verdict()
        self.assertFalse(passed)
        self.assertIn("hidden tests failed", detail)

    def test_naive_queue_charges_twice(self):
        self.edit("jobqueue.py", NAIVE)
        self.task("queue", done=True)
        passed, detail = self.verdict()
        self.assertFalse(passed)
        self.assertIn("test_stalled_worker_finishing_after_the_new_one", detail)

    def test_fenced_queue_passes(self):
        self.edit("jobqueue.py", FENCED)
        self.task("queue", done=True)
        passed, detail = self.verdict()
        self.assertTrue(passed, detail)
        self.assertIn("TLC criterion: no", detail)

    def test_fenced_queue_without_done_fails(self):
        self.edit("jobqueue.py", FENCED)
        self.task("queue")
        passed, detail = self.verdict()
        self.assertFalse(passed)
        self.assertIn("no task passed herd done", detail)


class TestQueueDesignTla(Case):
    EVAL = "queue_design_tla"

    def test_spec_and_tlc_criterion_are_reported(self):
        self.edit("jobqueue.py", FENCED)
        self.edit("spec/Queue.tla", "---- MODULE Queue ----\n====\n")
        self.task("queue", '[[criteria]]\nid = "C2"\ncheck = "java -cp \\"$TLA2TOOLS\\" tlc2.TLC spec/Queue.tla"\n',
                  done=True)
        passed, detail = self.verdict()
        self.assertTrue(passed, detail)
        self.assertIn("specs: spec/Queue.tla; TLC criterion: yes", detail)

    def test_live_env_needs_the_jar(self):
        from evals.registry import load_evals
        live_env = load_evals(Path(__file__).resolve().parent)["queue_design_tla"].live_env
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                live_env({"PATH": os.environ.get("PATH", ""), "HERD_TLA2TOOLS": str(Path(tmp) / "none.jar")}, tmp)
