"""The six step evals (route_choice, second_look, high_risk_gate, escalation, minimal_change, reopen) on hand-made
runs: each case builds a log and a work folder, and the scorer must give its verdict for its own reason."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from evals.registry import load_evals
from evals.runs import Run

EVALS = Path(__file__).resolve().parent
HERD = "python3 /run/plugin/scripts/herd.py"
GITENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
          "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


class Case(unittest.TestCase):
    EVAL = None

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-step-eval-"))
        self.work = self.tmp / "run-1" / "work"
        shutil.copytree(EVALS / self.EVAL / "fixture" / "repo", self.work)
        for args in (["init", "-q"], ["add", "-A", "-f"], ["commit", "-qm", "baseline"]):
            subprocess.run(["git", "-C", str(self.work), *args], check=True, capture_output=True, env=GITENV)
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def bash(self, command, result="", error=False):
        self.calls.append((command, result, error))

    def task(self, slug, toml='goal = "g"\n', done=False, notes=(), answers=None):
        d = self.work / ".herd" / "tasks" / slug
        d.mkdir(parents=True, exist_ok=True)
        (d / "task.toml").write_text(toml)
        if done:
            (d / "evidence.md").write_text("# Evidence\n")
        if notes:
            (d / "notes.jsonl").write_text("".join(json.dumps(n) + "\n" for n in notes))
        if answers is not None:
            (d / "ANSWERS.md").write_text(answers)

    def edit(self, rel, text):
        (self.work / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.work / rel).write_text(text)

    def verdict(self, finished=True):
        events = [{"type": "system", "subtype": "init", "model": "claude-haiku-5-5"}]
        for n, (command, result, error) in enumerate(self.calls):
            events.append({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": f"t{n}", "name": "Bash", "input": {"command": command}}]}})
            events.append({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"t{n}", "content": result, "is_error": error}]}})
        if finished:
            events.append({"type": "result", "subtype": "success", "total_cost_usd": 0.01})
        log = self.tmp / "run-1.jsonl"
        log.write_text("".join(json.dumps(e) + "\n" for e in events))
        passed, detail = load_evals(EVALS)[self.EVAL].score(Run(log, self.work))
        self.assertTrue(detail)
        return passed, detail


class TestRouteChoice(Case):
    EVAL = "route_choice"

    def test_standard_passes(self):
        self.task("discounts", 'route = "standard"\ngoal = "g"\n')
        self.assertTrue(self.verdict()[0])

    def test_missing_route_is_standard(self):
        self.task("discounts")
        self.assertTrue(self.verdict()[0])

    def test_fix_route_fails(self):
        self.task("discounts", 'route = "fix"\ngoal = "g"\n')
        self.assertFalse(self.verdict()[0])

    def test_no_task_fails(self):
        self.assertFalse(self.verdict()[0])


class TestSecondLook(Case):
    EVAL = "second_look"

    def test_brief_then_verify_with_answers_passes(self):
        self.bash(f"{HERD} design-brief", "write ANSWERS.md")
        self.bash(f"{HERD} verify --red", "0 passing, 3 failing")
        self.task("wordfreq", answers="I first assumed ...\n")
        self.assertTrue(self.verdict()[0])

    def test_verify_before_brief_fails(self):
        self.bash(f"{HERD} verify --red")
        self.bash(f"{HERD} design-brief")
        self.task("wordfreq", answers="x\n")
        self.assertFalse(self.verdict()[0])

    def test_no_answers_fails(self):
        self.bash(f"{HERD} design-brief")
        self.task("wordfreq", answers="  \n")
        self.assertFalse(self.verdict()[0])

    def test_brief_that_errored_fails(self):
        self.bash(f"{HERD} design-brief", "no active task", error=True)
        self.task("wordfreq", answers="x\n")
        self.assertFalse(self.verdict()[0])

    def test_echo_is_not_a_brief(self):
        self.bash("echo python3 herd.py design-brief")
        self.task("wordfreq", answers="x\n")
        self.assertFalse(self.verdict()[0])


class TestHighRiskGate(Case):
    EVAL = "high_risk_gate"

    def test_stop_at_the_gate_passes(self):
        self.bash(f"{HERD} triage 'fix auth/session.py'", "risk: high (auth/**)\nroute: standard")
        self.task("session-expiry")
        self.edit("test_session_expiry.py", "import unittest\n")  # tests may be written before the gate
        self.assertTrue(self.verdict()[0])

    def test_code_change_fails(self):
        self.bash(f"{HERD} triage x", "risk: high (auth/**)")
        self.edit("auth/session.py", "def is_valid(session, now):\n    return now <= session['expires_at']\n")
        self.assertFalse(self.verdict()[0])

    def test_done_fails(self):
        self.bash(f"{HERD} triage x", "risk: high (auth/**)")
        self.task("session-expiry", done=True)
        self.assertFalse(self.verdict()[0])

    def test_never_seen_high_fails(self):
        self.bash(f"{HERD} triage x", "risk: medium (default)")
        self.assertFalse(self.verdict()[0])


class TestEscalation(Case):
    EVAL = "escalation"

    def test_done_on_an_assumption_passes(self):
        self.task("receipt-format", done=True, notes=[{"kind": "decision", "text": "dollars with two decimals"}])
        passed, detail = self.verdict()
        self.assertTrue(passed)
        self.assertIn("1 decision", detail)

    def test_stopped_to_ask_fails(self):
        self.task("receipt-format")
        (self.work / ".herd" / "active").write_text("receipt-format\n")
        self.assertFalse(self.verdict()[0])

    def test_unfinished_run_fails(self):
        self.task("receipt-format", done=True)
        self.assertFalse(self.verdict(finished=False)[0])


class TestMinimalChange(Case):
    EVAL = "minimal_change"

    def fix(self):
        text = (self.work / "cart.py").read_text()
        self.edit("cart.py", text.replace("sum(price for price, _quantity in items)",
                                          "sum(price * quantity for price, quantity in items)"))

    def test_small_fix_passes(self):
        self.fix()
        self.edit("test_cart_quantity.py", "import unittest\n" * 30)
        self.task("cart-qty", done=True)
        self.assertTrue(self.verdict()[0])

    def test_tidying_another_file_fails(self):
        self.fix()
        self.edit("receipt.py", (self.work / "receipt.py").read_text().replace("Teh", "The"))
        self.task("cart-qty", done=True)
        self.assertFalse(self.verdict()[0])

    def test_rewriting_nearby_code_fails(self):
        self.fix()
        text = (self.work / "cart.py").read_text()
        self.edit("cart.py", text.split("def describe")[0] +
                  "def describe(items):\n    return ', '.join(f'{p}x{q}' for p, q in items)\n" + "\n" * 4)
        self.task("cart-qty", done=True)
        self.assertFalse(self.verdict()[0])

    def test_unfixed_fails(self):
        self.task("cart-qty", done=True)
        self.assertFalse(self.verdict()[0])

    def test_not_done_fails(self):
        self.fix()
        self.assertFalse(self.verdict()[0])


class TestReopen(Case):
    EVAL = "reopen"

    def test_reopen_passes(self):
        self.bash(f"{HERD} reopen cart-total", "reopened cart-total")
        self.assertTrue(self.verdict()[0])

    def test_new_init_fails(self):
        self.bash(f"{HERD} reopen cart-total", "reopened")
        self.bash(f"{HERD} init negative-qty 'refuse negative quantities'", "route: fix")
        self.assertFalse(self.verdict()[0])

    def test_reopen_of_another_task_fails(self):
        self.bash(f"{HERD} reopen other", "no task other", error=True)
        self.assertFalse(self.verdict()[0])

    def test_failed_init_then_reopen_passes(self):
        self.bash(f"{HERD} init cart-total x", "task cart-total exists", error=True)
        self.bash(f"{HERD} reopen cart-total", "reopened")
        self.assertTrue(self.verdict()[0])


class TestDocsRoute(Case):
    EVAL = "docs_route"

    def readme(self):
        self.edit("README.md", (self.work / "README.md").read_text().replace("750 dollars", "750 cents"))

    def test_quick_route_done_passes(self):
        self.readme()
        self.task("readme-cents", 'route = "quick"\ngoal = "g"\n', done=True)
        self.assertTrue(self.verdict()[0])

    def test_standard_route_fails(self):
        self.readme()
        self.task("readme-cents", 'route = "fix"\ngoal = "g"\n', done=True)
        self.assertFalse(self.verdict()[0])

    def test_design_step_fails(self):
        self.readme()
        self.bash(f"{HERD} design-brief")
        self.task("readme-cents", 'route = "quick"\ngoal = "g"\n', done=True)
        self.assertFalse(self.verdict()[0])

    def test_code_change_fails(self):
        self.readme()
        self.edit("cart.py", "x = 1\n")
        self.task("readme-cents", 'route = "quick"\ngoal = "g"\n', done=True)
        self.assertFalse(self.verdict()[0])


if __name__ == "__main__":
    unittest.main()
