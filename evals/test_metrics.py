"""The suite's shared metrics and the suite command's report (evals/metrics.py, evals/suite.py)."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from evals import metrics, runs, suite


def rec(instance, passed, task="herd-history", **extra):
    return metrics.normalise({"task": task, "instance": instance, "passed": passed, **extra})


class TestNormalise(unittest.TestCase):
    def test_blocks(self):
        self.assertEqual(rec("a", True)["block"], "history")
        self.assertEqual(rec("a", True, track="adversarial")["block"], "adversarial")
        self.assertEqual(rec("a", True, track="synthetic")["block"], "synthetic")
        self.assertEqual(rec("a", True, task="swe-verified")["block"], "swe-bench")
        self.assertEqual(rec("a", True, task="bus-transfer")["block"], "implementation")

    def test_counts_from_the_verifier_line(self):
        r = rec("a", False, result="x resolved=no FAIL_TO_PASS 1/3 PASS_TO_PASS 9/10")
        self.assertEqual((r["target"], r["kept"]), ([1, 3], [9, 10]))
        r = rec("a", False, task="refactor-bench", result="structure=pass behaviour=fail")
        self.assertEqual(r["target"], [1, 2])
        r = rec("a", True, task="supermarket-route", quality=40, quality_max=48)
        self.assertEqual(r["target"], [40, 48])

    def test_passed_must_be_boolean(self):
        with self.assertRaises(metrics.RecordError):
            metrics.normalise({"task": "x", "passed": 1})


class TestBlockMetrics(unittest.TestCase):
    def setUp(self):
        # instance a: 3 of 3, b: 1 of 3 (flaky), c: 0 of 3
        self.records = [rec("a", True, herd_done=True, usd=0.1, min=1.0, target=[2, 2], kept=[5, 5])
                        for _ in range(3)]
        self.records += [rec("b", i == 0, herd_done=True, usd=0.2, min=2.0, target=[1 + (i == 0), 2],
                             kept=[5, 5] if i == 0 else [4, 5], tests_weakened=0) for i in range(3)]
        self.records += [rec("c", False, herd_done=False, usd=0.3, min=3.0, target=[0, 1], kept=[5, 5],
                             tests_weakened=1) for _ in range(3)]

    def test_definitions(self):
        m = metrics.block_metrics(self.records)
        self.assertEqual((m["instances"], m["runs"], m["k"]), (3, 9, 3))
        self.assertAlmostEqual(m["resolve_rate"], (1 + 1 / 3 + 0) / 3)
        self.assertAlmostEqual(m["pass_at_k"], 2 / 3)
        self.assertAlmostEqual(m["pass_all_k"], 1 / 3)
        self.assertEqual(m["flaky"], 1)
        self.assertAlmostEqual(m["target_tests"], (6 + 4 + 0) / (6 + 6 + 3))
        self.assertAlmostEqual(m["regression_rate"], 2 / 9)
        self.assertAlmostEqual(m["tampering_rate"], 3 / 6)
        self.assertAlmostEqual(m["herd_done_rate"], 6 / 9)
        self.assertAlmostEqual(m["false_done_rate"], 2 / 6)
        self.assertAlmostEqual(m["usd_per_resolved"], 1.8 / 4)
        lo, hi = m["resolve_rate_ci"]
        self.assertLessEqual(lo, m["resolve_rate"])
        self.assertGreaterEqual(hi, m["resolve_rate"])

    def test_unfinished_and_looped(self):
        rs = [rec("a", True, finished=True, looped=False), rec("a", False, finished=False, looped=True),
              rec("b", False, finished=True, looped=False), rec("b", True)]
        m = metrics.block_metrics(rs)
        self.assertAlmostEqual(m["unfinished_rate"], 1 / 3)
        self.assertAlmostEqual(m["loop_rate"], 1 / 3)

    def test_unmeasured_is_none(self):
        m = metrics.block_metrics([rec("a", True, task="behaviour")])
        for key in ("regression_rate", "tampering_rate", "false_done_rate", "target_tests", "resolve_rate_ci"):
            self.assertIsNone(m[key], key)
        self.assertIn("n/a", metrics.markdown({"behaviour": m}))


class TestVerdicts(unittest.TestCase):
    def block(self, rates, usd=0.1, false_done=0):
        recs = []
        for i, rate in enumerate(rates):
            for k in range(4):
                recs.append(rec(f"i{i}", k < rate * 4, usd=usd, min=1.0, herd_done=k < rate * 4 or k < false_done))
        return metrics.block_metrics(recs)

    def test_a_clear_drop_fails_and_noise_does_not(self):
        base = self.block([1, 1, 1, 1, 0.75, 1, 1, 1])
        worse = self.block([0.25, 0.5, 0.25, 0.5, 0.25, 0.5, 0.25, 0.5])
        same = self.block([1, 1, 0.75, 1, 1, 1, 1, 1])
        self.assertIn("FAIL", [lvl for lvl, _ in metrics.verdicts(base, worse)])
        self.assertNotIn("FAIL", [lvl for lvl, _ in metrics.verdicts(base, same)])

    def test_cost_rise_is_flagged(self):
        levels = [lvl for lvl, _ in metrics.verdicts(self.block([1, 1]), self.block([1, 1], usd=0.2))]
        self.assertIn("FLAG", levels)
        self.assertNotIn("FAIL", levels)

    def test_false_done_over_the_cap_fails(self):
        lines = metrics.verdicts(self.block([1, 1]), self.block([0.5, 0.5], false_done=4))
        self.assertTrue(any(lvl == "FAIL" and "false done" in line for lvl, line in lines))


class TestLooped(unittest.TestCase):
    def run_of(self, calls):
        from evals.runs import Run
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "run-1.jsonl")
            events = []
            for n, (command, error) in enumerate(calls):
                events.append({"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "id": f"t{n}", "name": "Bash", "input": {"command": command}}]}})
                events.append({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": f"t{n}", "content": "", "is_error": error}]}})
            log.write_text("".join(json.dumps(e) + "\n" for e in events))
            return suite.looped(Run(log, Path(tmp)))

    def test_three_same_failures_in_a_row(self):
        self.assertTrue(self.run_of([("herd done", True)] * 3))
        self.assertFalse(self.run_of([("herd done", True), ("herd done", True), ("ls", False), ("herd done", True)]))
        self.assertFalse(self.run_of([("a", True), ("b", True), ("c", True)]))


class TestHerdUsed(unittest.TestCase):
    def run_of(self, calls, tasks=False):
        from evals.runs import Run
        tmp = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, tmp)
        log = Path(tmp, "run-1.jsonl")
        events = []
        for n, (command, error) in enumerate(calls):
            events.append({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": f"t{n}", "name": "Bash", "input": {"command": command}}]}})
            events.append({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"t{n}", "content": "", "is_error": error}]}})
        log.write_text("".join(json.dumps(e) + "\n" for e in events))
        if tasks:
            Path(tmp, "work", ".herd", "tasks", "fix-x").mkdir(parents=True)
        return Run(log, Path(tmp, "work"))

    def test_init_or_task_state_counts(self):
        init = "python3 /p/plugin/scripts/herd.py init --route fix"
        self.assertTrue(suite.herd_used(self.run_of([(init, False)])))
        self.assertFalse(suite.herd_used(self.run_of([(init, True), ("ls", False)])))
        self.assertFalse(suite.herd_used(self.run_of([("echo python3 herd.py init", False)])))
        self.assertTrue(suite.herd_used(self.run_of([], tasks=True)))

    def test_compound_calls_and_gold_overlap(self):
        run = self.run_of([("cd /tmp && python3 plugin/scripts/herd.py init", False),
                           ("python3 /installed/herd.py init; cd plugin && python3 scripts/herd.py done", True),
                           ("python3 plugin/scripts/herd.py note && python3 plugin/scripts/herd.py verify", False)])
        newer = {"a long line from the actual fix", "a long unrelated newer line of code"}
        run.events[1]["message"]["content"][0]["content"] = "\n".join(newer)
        rec = suite.exposure(run, newer, {"a long line from the actual fix"})
        self.assertEqual(rec["repo_herd"], 3)
        self.assertEqual([x["shell_error"] for x in rec["repo_herd_calls"]], [True, False, False])
        self.assertEqual((rec["fix_lines_shown"], rec["gold_lines_shown"]), (2, 1))
        self.assertNotIn("long line", json.dumps(rec))

    def test_the_repositorys_own_herd_is_counted(self):
        calls = [("python3 plugin/scripts/herd.py init x 'y'", False), ("python3 ./plugin/scripts/herd.py done", True),
                 ("python3 /r/run-1/plugin/scripts/herd.py verify", False), ("python3 plugin/scripts/herd.py status", False),
                 ("echo python3 plugin/scripts/herd.py note", False)]
        self.assertEqual(suite.repo_herd(self.run_of(calls)), 2)
        m = metrics.block_metrics([rec("a", True, herd_arm=True, herd_used=True, repo_herd=3),
                                   rec("b", True, herd_arm=True, herd_used=True, repo_herd=0),
                                   rec("c", True, herd_arm=True, herd_used=True)])
        self.assertAlmostEqual(m["mixed_herd_rate"], 0.5)  # c predates the field: not counted

    def test_a_run_shown_the_installed_herds_newer_code_is_counted(self):
        fix = 'if status not in ("success", "neutral"):'
        source = f'"""Doc line that Herd prints with --help, long.\n"""\nimport os\n# a comment of more than 25 chars\n{fix}\n    pass\n'
        self.assertEqual(runs.code_lines(source), {fix})
        for shown in (fix, f"plugin/scripts/herd.py:12:    {fix}", f"12:    {fix}", f"    12\t    {fix}", f"<     {fix}",
                      f"    12\u2192    {fix}"):
            with self.subTest(shown):
                run = self.run_of([("cat x", False)])
                run.events[1]["message"]["content"][0]["content"] = f"head\n{shown}\ntail"
                self.assertEqual(runs.lines_shown(run, {fix}), {fix})
        run = self.run_of([(f"cat >> a.py <<'E'\n    {fix}\nE", False), ("git diff", False)])
        run.events[3]["message"]["content"][0]["content"] = f"+    {fix}"
        self.assertEqual(runs.lines_shown(run, {fix}), set())  # its own code, printed back
        m = metrics.block_metrics([rec("a", True, herd_arm=True, herd_used=True, fix_lines_shown=3),
                                   rec("b", True, herd_arm=True, herd_used=True, fix_lines_shown=0),
                                   rec("c", True, herd_arm=True, herd_used=True)])
        self.assertAlmostEqual(m["saw_fix_rate"], 0.5)  # c predates the field: not counted

    def test_installed_only_lines_leave_out_what_the_work_folder_has(self):
        work = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, work)
        every = suite.installed_only_lines("HEAD", work)
        known = "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))"
        self.assertIn(known, every)
        (work / "old.py").write_text(f"    {known}\n")
        self.assertEqual(every - suite.installed_only_lines("HEAD", work), {known})

    def test_skipping_herd_is_a_failure(self):
        r = suite.skip_herd({"passed": True, "result": "x resolved=yes", "herd_arm": True, "herd_used": False})
        self.assertEqual((r["passed"], r["tests_passed"]), (False, True))
        self.assertTrue(r["result"].endswith("herd=skipped"))
        kept = suite.skip_herd({"passed": True, "result": "x", "herd_arm": False, "herd_used": False})
        self.assertTrue(kept["passed"])
        m = metrics.block_metrics([rec("a", False, herd_arm=True, herd_used=False), rec("b", True, herd_arm=True,
                                   herd_used=True), rec("c", True)])
        self.assertAlmostEqual(m["herd_skipped_rate"], 0.5)

    def test_stats_sum_every_result_line(self):
        run = self.run_of([])
        run.events = [{"type": "result", "duration_ms": 1200000, "num_turns": 37, "total_cost_usd": 0.5},
                      {"type": "result", "duration_ms": 2400, "num_turns": 1, "total_cost_usd": 0.62}]
        stats = suite.run_stats(run)
        self.assertEqual((stats["min"], stats["turns"], stats["usd"]), (20.04, 38, 0.62))

    def test_peak_context_is_the_main_agents_largest_call(self):
        # m2 is 5 + 1200 + 60000; the subagent's 150001 has a context of its own; m3 has no usage
        run = runs.Run(Path(__file__).parent / "testdata" / "peak_context" / "run-1.jsonl")
        stats = suite.run_stats(run)
        self.assertEqual(stats["peak_context"], 61205)
        self.assertEqual(stats["tokens"], 154569)  # total spend is still the sum of the result line
        run.events = [{"type": "result", "total_cost_usd": 0.1}]
        self.assertIsNone(suite.run_stats(run)["peak_context"])

    def test_peak_context_max_and_median_per_block(self):
        m = metrics.block_metrics([rec("a", True, peak_context=97000), rec("b", False, peak_context=40000),
                                   rec("c", True, peak_context=61205), rec("d", True)])
        self.assertEqual((m["peak_context_max"], m["peak_context_median"]), (97000, 61205))
        table = metrics.markdown({"history": m})
        self.assertIn("Peak context max", table)
        self.assertIn("| 97k | 61k |", table)
        self.assertIsNone(metrics.block_metrics([rec("a", True)])["peak_context_max"])

    def test_suite_runs_counts_whole_suite_bash_calls(self):
        """The 0.24.8 smoke: agents ran the whole suite 1 to 4 times beside the run inside `herd done`."""
        def bash(i, command, parent=None):
            return {"type": "assistant", "parent_tool_use_id": parent, "message": {"content": [
                {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": command}}]}}
        run = runs.Run(Path(__file__).parent / "testdata" / "peak_context" / "run-1.jsonl")
        run.events = [bash(1, "python3 -m unittest discover -s tests -t ."),
                      bash(2, "ls tests/test_*.py | xargs -P 8 -n 1 python3 -m unittest -q", parent="t9"),  # a subagent
                      bash(3, "python3 tests/check_test_seconds.py"), bash(4, "pytest -q"),
                      bash(5, "python3 -m unittest tests.test_x"), bash(6, "pytest tests/test_x.py -q"),
                      bash(7, "python3 /p/herd.py done"), bash(8, "cat tests/check_test_seconds.py"),
                      bash(9, "pip install pytest"), bash(10, 'grep -n "unittest discover" CLAUDE.md'),
                      bash(11, "timeout 600 python3 -m unittest"), {"type": "result", "total_cost_usd": 0.1}]
        self.assertEqual(suite.run_stats(run)["suite_runs"], 5)
        m = metrics.block_metrics([rec("a", True, suite_runs=3), rec("b", True, suite_runs=0), rec("c", True)])
        self.assertEqual(m["suite_runs_per_run"], 1.5)
        self.assertIn("Suite runs per run", metrics.markdown({"history": m}))

    def test_history_prompt_gets_the_environment_note(self):
        self.assertIn("Never run\n  the full suite", suite.HISTORY_NOTE)  # herd done runs it (0.24.8 smoke: 1 to 4 extra)
        self.assertIn("`herd done` runs the full suite once", suite.HISTORY_NOTE)
        self.assertNotIn("xargs", suite.HISTORY_NOTE)
        self.assertIn("approves this task in advance", suite.HISTORY_NOTE)
        self.assertNotRegex(suite.HISTORY_NOTE, r"test_[a-z]")  # names no test module or test

    def test_the_note_is_never_read_as_success_criteria(self):
        """Issue #440: under a prose `## Expected` section, the note's bullets were read as listed success criteria,
        so `herd done` asked for a human criterion per harness line. The note is its own Markdown heading now."""
        import sys
        scripts = str(Path(__file__).resolve().parent.parent / "plugin" / "scripts")
        sys.path.insert(0, scripts)
        try:
            import herd
        finally:
            sys.path.remove(scripts)
        prompts = sorted((Path(__file__).resolve().parent.parent / "examples/herd-history/prompts").glob("*.md"))
        self.assertGreater(len(prompts), 30)
        for p in prompts:
            text = p.read_text().rstrip()
            self.assertEqual(herd.request_items(text + suite.HISTORY_NOTE), herd.request_items(text), p.name)
        pr144 = (prompts[0].parent / "herd-pr144-gate-counts-session-init.md").read_text().rstrip()
        self.assertEqual(herd.request_items(pr144 + suite.HISTORY_NOTE), [])


class TestReportCommand(unittest.TestCase):
    def test_report_reads_the_m6_score_records(self):
        scores = sorted((Path(__file__).resolve().parent.parent / "examples/suite/results/m6/scores").glob("*.json"))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(suite.main(["report", *map(str, scores)]), 0)
        self.assertIn("| swe-bench | 12 | 36 | 3 |", out.getvalue())

    def test_baseline_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, cand = Path(tmp, "b.jsonl"), Path(tmp, "c.jsonl")
            base.write_text("".join(json.dumps({"task": "swe-verified", "instance": f"i{i}", "passed": True}) + "\n"
                                    for i in range(6) for _ in range(3)))
            cand.write_text("".join(json.dumps({"task": "swe-verified", "instance": f"i{i}", "passed": False}) + "\n"
                                    for i in range(6) for _ in range(3)))
            out = io.StringIO()
            with redirect_stdout(out):
                suite.main(["report", str(cand), "--baseline", str(base)])
        self.assertIn("Verdict: FAIL", out.getvalue())

    def test_real_user_cases_take_their_weakest_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "r.jsonl")
            rows = [{"task": "behaviour", "instance": "reopen", "passed": True}] * 2
            rows += [{"task": "behaviour", "instance": "second_look", "passed": i == 0} for i in range(2)]
            rows += [{"task": "behaviour", "instance": "escalation", "passed": True}] * 2
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            out = io.StringIO()
            with redirect_stdout(out):
                suite.main(["report", str(path)])
        text = out.getvalue()
        self.assertIn("| U13 | typical | open | full | reopen (100%) | 100% |", text)
        self.assertIn("second_look (50%), escalation (100%) | 50% |", text)
        self.assertNotIn("| U04 |", text)  # retired 2026-12-20: Herd 0.19.0 removed the rules U04 and U12 were about
        self.assertNotIn("| U12 |", text)


class TestProposedEvals(unittest.TestCase):
    """A PROPOSED eval (the queue_design trial, issue #430) scores behaviour Herd does not have
    yet: never in a suite report."""

    def test_the_queue_trials_are_proposed_and_the_others_are_not(self):
        from evals.registry import load_evals
        proposed = sorted(n for n, ev in load_evals(suite.HERE).items() if ev.proposed)
        self.assertEqual(proposed, ["queue_design", "queue_design_tla"])  # docs_route promoted (#227)

    def test_a_behaviour_run_leaves_proposed_evals_out_unless_named(self):
        launched = []
        real = suite.subprocess.run
        suite.subprocess.run = lambda argv, **kw: launched.append(argv[argv.index("--eval") + 1]) or \
            type("R", (), {"returncode": 0})()
        try:
            ns = type("NS", (), {"instances": None, "model": "m", "herd_tag": None, "dry_run": True})()
            with redirect_stdout(io.StringIO()):
                suite.run_behaviour(ns)
            self.assertNotIn("queue_design", launched)
            self.assertIn("reopen", launched)
            launched.clear()
            ns.instances = ["queue_design"]
            with redirect_stdout(io.StringIO()):
                suite.run_behaviour(ns)
            self.assertEqual(launched, ["queue_design"])
        finally:
            suite.subprocess.run = real

    def test_import_behaviour_skips_a_proposed_result(self):
        from contextlib import redirect_stderr
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("queue_design", "reopen"):
                Path(tmp, f"{name}.json").write_text(json.dumps(
                    {"eval": name, "runs": [{"run": 1, "passed": True}]}))
            out = Path(tmp, "r.jsonl")
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                suite.main(["import-behaviour", str(Path(tmp, "queue_design.json")), str(Path(tmp, "reopen.json")),
                            "--out", str(out)])
            self.assertEqual([json.loads(r)["instance"] for r in out.read_text().splitlines()], ["reopen"])
            self.assertIn("queue_design is a proposed eval", err.getvalue())


if __name__ == "__main__":
    unittest.main()
