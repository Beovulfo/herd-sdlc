"""`herd pr` never leaves a PR ready for review while its CI is red or still running (issue #325).

Reuses the fake `gh` and the temporary repository of tests.test_pr_flags; a wrapper in front of that `gh` answers
`gh pr checks BRANCH --json name,state,bucket` from the environment (GH_CHECKS_OUT: the JSON text, GH_CHECKS_EXIT).
With GH_CHECKS_OUT unset it behaves as gh does for a commit with no checks: empty stdout, a message on stderr, exit 1.
The final state of the PR is worked out from the logged `gh` calls by `final_state`, written apart from herd.
`python3 -m tests.test_pr_ready_gate example FILE|refuse-red|refuse-unreadable` runs one case by hand.
"""
import json
import os
import random
import shutil
import sys
import unittest
from unittest import mock

from scripts import herd
from tests.test_pr_flags import Repo, Base

WRAPPER = f"""#!{sys.executable}
import json, os, sys
a = sys.argv[1:]
if a[:2] == ["pr", "checks"]:
    with open(os.environ["GH_LOG"], "a") as f:
        f.write(json.dumps(a) + "\\n")
    if "GH_CHECKS_OUT" in os.environ:
        sys.stdout.write(os.environ["GH_CHECKS_OUT"])
        sys.exit(int(os.environ.get("GH_CHECKS_EXIT", "0")))
    sys.exit("no checks reported on the 'herd/t' branch")
os.execv(sys.argv[0] + ".base", [sys.argv[0] + ".base", *a])
"""
RED, CANCEL, PENDING, GREEN, SKIP = "fail", "cancel", "pending", "pass", "skipping"
STATE = {RED: "FAILURE", CANCEL: "CANCELLED", PENDING: "PENDING", GREEN: "SUCCESS", SKIP: "SKIPPED"}


def checks_json(buckets):
    return json.dumps([{"name": f"n{i}", "state": STATE.get(b, "X"), "bucket": b} for i, b in enumerate(buckets)])


class GateRepo(Repo):
    def __init__(self):
        super().__init__()
        gh = self.work.parent / "bin" / "gh"
        gh.rename(str(gh) + ".base")
        gh.write_text(WRAPPER)
        gh.chmod(0o755)

    def workflows(self):
        (self.work / ".github/workflows").mkdir(parents=True)
        (self.work / ".github/workflows/ci.yml").write_text("on: push\n")
        self.git("add", ".github")
        self.git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "-m", "ci")

    def no_workflows(self):
        """Back to a repository without workflows: the next case must not see the last one's."""
        if (self.work / ".github").exists():
            shutil.rmtree(self.work / ".github")
            self.git("add", "-A")
            self.git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "-m", "no ci")


def final_state(calls, existing):
    """'draft' or 'ready' from the gh calls in order. An open PR is assumed ready before herd touches it."""
    state = "ready" if existing else None
    for c in calls:
        if c[:2] == ["pr", "create"]:
            state = "draft" if "--draft" in c else "ready"
        elif c[:2] == ["pr", "ready"]:
            state = "draft" if "--undo" in c else "ready"
    return state


def expected(buckets, workflows):
    """(final state, must exit 0) for a list of buckets. Written apart from herd."""
    if not buckets:
        return ("draft", True) if workflows else ("ready", True)
    if any(b in (RED, CANCEL) for b in buckets):
        return "draft", False
    if any(b == PENDING for b in buckets):
        return "draft", True
    if all(b in (GREEN, SKIP) for b in buckets):
        return "ready", True
    return "draft", False  # a bucket nobody knows is not green


class Gate(Base):
    @classmethod
    def setUpClass(cls):  # one repository per class: each test starts from its reset state (speed, issue #325)
        cls.shared = GateRepo()
        cls.addClassCleanup(cls.shared.tmp.cleanup)

    def setUp(self):
        self.repo = self.shared
        self.repo.reset()

    def pr(self, buckets=None, exit_code=None, out=None, existing=False, workflows=False, args=("--yes",)):
        """Run `herd pr`; returns (result, final state)."""
        if workflows and not (self.repo.work / ".github").exists():
            self.repo.workflows()
        if not workflows:
            self.repo.no_workflows()
        self.repo.reset()
        env = {}
        if buckets is not None or out is not None:
            env["GH_CHECKS_OUT"] = out if out is not None else checks_json(buckets)
            bs = buckets or []
            env["GH_CHECKS_EXIT"] = str(exit_code if exit_code is not None else
                                        1 if RED in bs else 8 if PENDING in bs else 0)
        if existing:
            env["GH_OPEN"] = "1"
        p = self.repo.herd("pr", *args, **env)
        self.assertNotIn("Traceback", p.stderr)
        return p, final_state(self.repo.calls(), existing)

    def check_case(self, buckets, workflows=False, existing=False):
        p, state = self.pr(buckets, workflows=workflows, existing=existing)
        want_state, want_ok = expected(buckets, workflows)
        self.assertEqual(state, want_state, (buckets, workflows, existing, p.stdout, p.stderr, self.repo.calls()))
        self.assertEqual(p.returncode == 0, want_ok, (buckets, p.stderr))
        if want_state == "draft":
            failed = [f"n{i}" for i, b in enumerate(buckets) if b in (RED, CANCEL)]
            for name in failed:  # the message names each failed check
                self.assertIn(name, p.stderr + p.stdout, (buckets, p.stderr))
            if want_ok:  # waiting for CI: the way to mark it ready once green
                self.assertIn("gh pr ready herd/t", p.stdout + p.stderr)
        return p


class TestRed(Gate):
    def test_failed_check_keeps_a_new_pr_draft_and_is_named(self):
        p = self.check_case([GREEN, RED, GREEN])
        self.assertIn("n1", p.stderr)
        self.assertNotIn("n0", p.stderr)

    def test_failed_check_on_an_open_ready_pr_turns_it_back_to_draft(self):
        self.check_case([RED], existing=True)
        self.assertIn(["pr", "ready", "herd/t", "--undo"], self.repo.calls())

    def test_cancelled_and_failed_both_count_and_the_message_names_both(self):
        self.check_case([CANCEL, RED, GREEN], workflows=True)

    def test_with_workflows_too(self):
        self.check_case([RED, PENDING], workflows=True)


class TestPending(Gate):
    def test_running_checks_leave_the_pr_draft_and_print_the_ready_command(self):
        p = self.check_case([GREEN, PENDING])
        self.assertIn("gh pr ready herd/t", p.stdout + p.stderr)

    def test_running_checks_on_an_open_pr(self):
        self.check_case([PENDING], existing=True)
        self.assertIn(["pr", "ready", "herd/t", "--undo"], self.repo.calls())

    def test_workflows_exist_but_no_check_is_registered_yet(self):
        self.check_case([], workflows=True)
        self.check_case([], workflows=True, existing=True)

    def test_gh_prints_nothing_and_fails_with_workflows_present(self):
        p, state = self.pr(out="", exit_code=1, workflows=True)
        self.assertEqual((state, p.returncode), ("draft", 0))
        self.assertIn("gh pr ready herd/t", p.stdout + p.stderr)


class TestGreen(Gate):
    def test_all_green_is_marked_ready(self):
        self.check_case([GREEN, GREEN], workflows=True)
        self.assertEqual(final_state(self.repo.calls(), False), "ready")

    def test_skipped_checks_do_not_block(self):
        self.check_case([GREEN, SKIP, SKIP], workflows=True)

    def test_a_repo_without_ci_is_ready_as_today(self):
        self.check_case([])
        create = self.repo.call("create")
        self.assertNotIn("--draft", create)

    def test_open_pr_with_green_checks_is_left_alone(self):
        self.check_case([GREEN], existing=True)
        self.assertIsNone(self.repo.call("ready"))

    def test_a_draft_request_asks_gh_nothing_about_checks(self):
        p, state = self.pr([RED], args=("--yes", "--draft"))
        self.assertEqual((p.returncode, state), (0, "draft"))
        self.assertEqual([c for c in self.repo.calls() if c[:2] == ["pr", "checks"]], [])

    def test_checks_come_from_gh_pr_checks_with_the_three_json_fields(self):
        self.pr([GREEN])
        call = [c for c in self.repo.calls() if c[:2] == ["pr", "checks"]]
        self.assertEqual(len(call), 1, self.repo.calls())
        self.assertEqual(call[0][call[0].index("--json") + 1], "name,state,bucket")


class TestDonePath(Gate):
    def open_pr(self, buckets, **env):
        self.repo.reset()
        env = {**self.repo.env, "GH_CHECKS_OUT": checks_json(buckets), "GH_CHECKS_EXIT": "1", **env}
        with mock.patch.dict(os.environ, env, clear=True):
            return herd.open_pr(self.repo.work, "t", yes=True)

    def test_open_pr_with_yes_runs_the_same_gate(self):
        with self.assertRaises(ValueError) as e:
            self.open_pr([RED, GREEN])
        self.assertIn("n0", str(e.exception))
        self.assertEqual(final_state(self.repo.calls(), False), "draft")

    def test_open_pr_green_returns_the_url_and_marks_nothing_draft(self):
        url = self.open_pr([GREEN], GH_CHECKS_EXIT="0")
        self.assertEqual(url, "https://example.invalid/pull/1")
        self.assertEqual(final_state(self.repo.calls(), False), "ready")

    def test_the_pr_is_recorded_even_when_blocked(self):
        with self.assertRaises(ValueError):
            self.open_pr([RED])
        self.assertTrue((self.repo.work / ".herd/tasks/t/pr").exists())


def generated(seed, n):
    rng = random.Random(seed)
    shapes = [[RED], [PENDING], [GREEN], [SKIP], [CANCEL], [], ["weird"]]
    out = [list(s) for s in shapes]
    while len(out) < n:
        k = rng.choice([1, 2, 3, 7, 40])
        out.append(rng.choices([GREEN, GREEN, GREEN, SKIP, PENDING, RED, CANCEL], k=k))
    return out


class TestGenerated(Gate):
    """Three generated lists per test, one `herd pr` each (about 1 s here): a new PR without workflows, a new PR with
    workflows, and an open PR, in turn."""

    def run_cases(self, seed, start):
        lists = generated(seed, start + 3)[start:]
        for buckets, (workflows, existing) in zip(lists, ((False, False), (True, False), (True, True))):
            self.check_case(buckets, workflows=workflows, existing=existing)

    def test_random_lists_a(self):
        self.run_cases(325, 7)

    def test_random_lists_b(self):
        self.run_cases(326, 7)

    def test_random_lists_c(self):
        self.run_cases(327, 7)

    def test_one_failed_check_among_three_hundred(self):
        rng = random.Random(7)
        buckets = [GREEN] * 300
        buckets[rng.randrange(300)] = RED
        self.check_case(buckets, workflows=True)

    def test_three_hundred_green(self):
        self.check_case([GREEN] * 300, workflows=True)


BAD = ("not json", "{}", "[1]", '[{"name": "a"}]', '[{"bucket": "pass"}]', '[{"name": "a", "bucket": "huh"}]',
       '[{"name": "a", "bucket": 3}]', "null", '[{"name": "a", "bucket": "pass"}')


class TestBadInput(Gate):
    """Three unreadable outputs per test: a new PR with workflows, an open PR, and a new PR without workflows."""

    def refuse(self, outs):
        for out, (workflows, existing) in zip(outs, ((True, False), (False, True), (False, False))):
            p, state = self.pr(out=out, exit_code=0, existing=existing, workflows=workflows)
            self.assertEqual(state, "draft", (out, p.stderr))
            self.assertEqual(p.returncode, 1, (out, p.stderr))
            self.assertTrue(p.stderr.strip(), out)

    def test_unreadable_output_one(self):
        self.refuse(BAD[0:3])

    def test_unreadable_output_two(self):
        self.refuse(BAD[3:6])

    def test_unreadable_output_three(self):
        self.refuse(BAD[6:9])

    def test_a_check_that_cannot_be_read_blocks_the_good_ones_next_to_it(self):
        good = {"name": "a", "state": "SUCCESS", "bucket": "pass"}
        p, state = self.pr(out=json.dumps([good, {"name": "b"}, good]), exit_code=0)
        self.assertEqual((state, p.returncode), ("draft", 1))


class TestCollision(Gate):
    def test_same_name_one_pass_one_fail_is_red(self):
        out = json.dumps([{"name": "build", "state": "SUCCESS", "bucket": "pass"},
                          {"name": "build", "state": "FAILURE", "bucket": "fail"}])
        p, state = self.pr(out=out, exit_code=1)
        self.assertEqual(state, "draft")
        self.assertEqual(p.returncode, 1)
        self.assertIn("build", p.stderr)

    def test_same_name_twice_in_a_different_order_gives_the_same_answer(self):
        a = {"name": "build", "state": "FAILURE", "bucket": "fail"}
        b = {"name": "build", "state": "SUCCESS", "bucket": "pass"}
        for order in ([a, b], [b, a]):
            p, state = self.pr(out=json.dumps(order), exit_code=1)
            self.assertEqual((state, p.returncode), ("draft", 1))

    def test_every_failed_check_with_one_name_is_still_listed_once_each(self):
        p, state = self.pr([RED, RED, GREEN])
        self.assertIn("n0", p.stderr)
        self.assertIn("n1", p.stderr)


class TestRecount(Gate):
    """The number of failed checks the message gives, if it gives one, equals the failed entries of the output."""

    def test_names_listed_equal_the_failed_entries(self):
        rng = random.Random(99)
        for _ in range(2):
            buckets = rng.choices([GREEN, RED, CANCEL, PENDING], k=rng.randint(1, 8))
            p, state = self.pr(buckets)
            failed = {f"n{i}" for i, b in enumerate(buckets) if b in (RED, CANCEL)}
            named = {f"n{i}" for i in range(len(buckets)) if f"n{i}" in p.stderr}
            self.assertEqual(named if failed else set(), failed, (buckets, p.stderr))


def by_hand(what, path=None):
    """Prints the final state for one case, as the hand-solved cases in the owned folder expect."""
    repo = GateRepo()
    try:
        env = {}
        if what == "example":
            from pathlib import Path
            text = Path(path).read_text()
            bs = [c["bucket"] for c in json.loads(text)]
            env = {"GH_CHECKS_OUT": text, "GH_CHECKS_EXIT": str(1 if RED in bs else 8 if PENDING in bs else 0)}
        elif what == "refuse-red":  # one check twice with different results
            env = {"GH_CHECKS_OUT": json.dumps([{"name": "b", "state": "SUCCESS", "bucket": "pass"},
                                                {"name": "b", "state": "FAILURE", "bucket": "fail"}]),
                   "GH_CHECKS_EXIT": "1"}
        elif what == "refuse-unreadable":  # a requested check with no bucket
            env = {"GH_CHECKS_OUT": '[{"name": "b"}]', "GH_CHECKS_EXIT": "0"}
        p = repo.herd("pr", "--yes", **env)
        state = final_state(repo.calls(), False)
        if what == "example":
            print(f"exit {p.returncode}")
            print(f"final {state}")
            return 0
        sys.stderr.write(p.stderr)
        return p.returncode if state == "draft" else 0
    finally:
        repo.tmp.cleanup()


if __name__ == "__main__":
    if sys.argv[1:2] and sys.argv[1] in ("example", "refuse-red", "refuse-unreadable"):
        sys.exit(by_hand(*sys.argv[1:3]))
    unittest.main()
