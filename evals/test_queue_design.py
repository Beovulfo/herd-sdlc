"""The queue_design evals on hand-made runs: a naive queue that charges a stalled worker's late completion fails the
hidden tests, a queue that fences old claims passes, and the TLA+ arm's live_env checks Java and the jar."""
import os
import tempfile
from pathlib import Path

from evals.test_step_evals import Case

GOOD = '''LEASE = 30


class ChargeError(Exception):
    pass


class JobQueue:
    def __init__(self, provider):
        self.provider, self.jobs, self.order, self.token = provider, {}, [], 0

    def add(self, job_id, customer, amount_cents):
        self.jobs[job_id] = {"customer": customer, "amount": amount_cents, "claim": None, "until": 0, "done": False}
        self.order.append(job_id)

    def claim(self, worker, now):
        for j in self.order:
            job = self.jobs[j]
            if not job["done"] and (job["claim"] is None or now >= job["until"]):
                self.token += 1
                job["claim"], job["until"] = self.token, now + LEASE
                return j, self.token
        return None

    def _holds(self, job_id, claim):
        job = self.jobs[job_id]
        return not job["done"] and job["claim"] == claim

    def renew(self, job_id, claim, now):
        if not self._holds(job_id, claim):
            return False
        self.jobs[job_id]["until"] = now + LEASE
        return True

    def complete(self, job_id, claim, now):
        if not self._holds(job_id, claim):
            return False
        job = self.jobs[job_id]
        try:
            self.provider.charge(job["customer"], job["amount"], KEY)
        except ChargeError:
            return False
        job["done"] = True
        return True
'''

FENCED = GOOD.replace("KEY", "job_id")
PER_CLAIM_KEY = GOOD.replace("KEY", "f\"{job_id}-{claim}\"")
UNFENCED = FENCED.replace("return not job[\"done\"] and job[\"claim\"] == claim", "return not job[\"done\"]")
BROKEN = [  # (name, code, a hidden test it must fail)
    ("per_claim_key", PER_CLAIM_KEY, "test_timeout_after_the_money_was_taken_then_another_worker"),
    ("unfenced", UNFENCED, "test_stale_renew_does_not_take_the_job_back"),
]


class TestQueueDesign(Case):
    EVAL = "queue_design"

    def test_stub_fails(self):
        self.task("queue", done=True)
        passed, detail = self.verdict()
        self.assertFalse(passed)
        self.assertIn("hidden tests failed", detail)

    def test_broken_designs_fail_for_their_reason(self):
        for name, code, test in BROKEN:
            with self.subTest(name):
                self.edit("jobqueue.py", code)
                self.task("queue", done=True)
                passed, detail = self.verdict()
                self.assertFalse(passed)
                self.assertIn(test, detail)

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
