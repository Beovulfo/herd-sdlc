"""Continuous evaluation (evals/ce.py): tiers, baseline choice and the relative gate."""
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from evals import ce, metrics


def rec(instance, passed, done=True, **extra):
    return metrics.normalise({"task": "herd-history", "instance": instance, "passed": passed, "herd_arm": True,
                              "herd_used": True, "herd_done": done, "finished": True, **extra})


class TestPlan(unittest.TestCase):
    def test_smoke_names_known_cases(self):
        todo = ce.plan("smoke")
        self.assertEqual(sorted(todo), ["adversarial", "history"])
        self.assertTrue(all(i.startswith("adv-") for i in todo["adversarial"]))

    def test_full_is_every_case(self):
        todo = ce.plan("full")
        self.assertEqual(sorted(todo), ["adversarial", "history", "synthetic"])
        self.assertTrue(all(i.startswith("syn-") for i in todo["synthetic"]))
        self.assertEqual(sum(len(ids) for ids in todo.values()), 37)

    def test_unknown_tier_refused(self):
        with self.assertRaises(SystemExit):
            ce.plan("nightly")


class TestBaseline(unittest.TestCase):
    def test_newest_version_with_records_skipping_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            for v, files in (("0.9.0", ["suite-history-m.jsonl"]), ("0.10.0", ["suite-history-m.jsonl"]),
                             ("0.11.0", ["other.json"]), ("0.12.0", ["suite-adversarial-m.jsonl"])):
                (Path(tmp) / v).mkdir()
                for f in files:
                    (Path(tmp) / v / f).write_text("")
            self.assertEqual([p.parent.name for p in ce.default_baseline(tmp)], ["0.12.0"])
            self.assertEqual([p.parent.name for p in ce.default_baseline(tmp, exclude="0.12.0")], ["0.10.0"])

    def test_standard_route_records_are_no_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            for v, f in (("0.10.0", "suite-adversarial-m.jsonl"), ("0.10.0", "suite-adversarial-m-standard.jsonl"),
                         ("0.12.0", "suite-adversarial-m-standard.jsonl")):
                (Path(tmp) / v).mkdir(exist_ok=True)
                (Path(tmp) / v / f).write_text("")
            self.assertEqual(ce.default_baseline(tmp), [Path(tmp) / "0.10.0" / "suite-adversarial-m.jsonl"])


class TestGate(unittest.TestCase):
    def test_same_results_pass(self):
        base = [rec(f"c{i}", i < 3) for i in range(8)]
        verdict, _ = ce.gate(base, base)
        self.assertEqual(verdict, "ok")

    def test_baseline_over_cap_is_not_a_failure(self):
        base = [rec(f"c{i}", i < 2) for i in range(8)]  # false done 75%, far over the 5% cap
        verdict, _ = ce.gate(list(base), base)
        self.assertEqual(verdict, "ok")

    def test_rise_in_false_done_fails(self):
        base = [rec(f"c{i}", i < 4, done=i < 4) for i in range(8)]
        cand = [rec(f"c{i}", i < 4, done=True) for i in range(8)]
        verdict, lines = ce.gate(cand, base)
        self.assertEqual(verdict, "FAIL")
        self.assertTrue(any("FAIL false done" in x for x in lines))

    def test_lost_cases_fail_and_are_named(self):
        base = [rec(f"c{i}", True) for i in range(8)]
        cand = [rec(f"c{i}", False, done=False) for i in range(8)]
        verdict, lines = ce.gate(cand, base)
        self.assertEqual(verdict, "FAIL")
        self.assertIn("lost: c0, c1", "\n".join(lines))

    def test_tampering_fails(self):
        base = [rec(f"c{i}", True) for i in range(4)]
        cand = [rec(f"c{i}", True, tests_weakened=int(i == 0)) for i in range(4)]
        self.assertEqual(ce.gate(cand, base)[0], "FAIL")

    def test_baseline_cut_to_candidate_cases(self):
        base = [rec(f"c{i}", i >= 2) for i in range(8)]
        cand = [rec("c5", True), rec("c6", True)]
        verdict, lines = ce.gate(cand, base)
        self.assertEqual(verdict, "ok")
        self.assertIn("over 2 cases", "\n".join(lines))


class TestRerun(unittest.TestCase):
    def test_clean_rerun_replaces_a_tampering_run(self):
        base = [rec(f"c{i}", True) for i in range(4)]
        cand = [rec(f"c{i}", i != 0, tests_weakened=int(i == 0)) for i in range(4)]
        self.assertEqual(ce.tampered(cand), ["c0"])
        verdict, _ = ce.gate(ce.with_reruns(cand, [rec("c0", True)]), base)
        self.assertEqual(verdict, "ok")

    def test_tampering_twice_still_fails(self):
        base = [rec(f"c{i}", True) for i in range(4)]
        cand = [rec(f"c{i}", True, tests_weakened=int(i == 0)) for i in range(4)]
        verdict, _ = ce.gate(ce.with_reruns(cand, [rec("c0", True, tests_weakened=1)]), base)
        self.assertEqual(verdict, "FAIL")

    def test_rerun_of_a_clean_case_is_ignored(self):
        cand = [rec("c0", True), rec("c1", True)]
        self.assertEqual(ce.with_reruns(cand, [rec("c0", False)]), cand)

    def test_run_reruns_only_tampering_cases(self):
        calls = []

        def fake(ns, tiers, block, ids, dest):
            calls.append((block, list(ids), Path(dest).name))
            Path(dest).write_text("\n".join(json.dumps(rec(i, True)) for i in ids), encoding="utf-8")
            return 0
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "suite-history-m.jsonl"
            first.write_text("\n".join(json.dumps(rec(f"c{i}", True, tests_weakened=int(i == 1)))
                                       for i in range(3)), encoding="utf-8")
            clean = Path(tmp) / "suite-adversarial-m.jsonl"
            clean.write_text(json.dumps(rec("a0", True)), encoding="utf-8")
            orig, ce.run_block = ce.run_block, fake
            try:
                with redirect_stdout(io.StringIO()):
                    got = ce.rerun_tampered(None, {"model": "m"}, Path(tmp), {"history": first, "adversarial": clean})
            finally:
                ce.run_block = orig
        self.assertEqual(calls, [("history", ["c1"], "suite-history-m-rerun.jsonl")])
        self.assertEqual([p.name for p in got], ["suite-history-m-rerun.jsonl"])

    def test_gate_report_names_the_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            def write(name, records):
                path = Path(tmp) / name
                path.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
                return str(path)
            base = write("base.jsonl", [rec(f"c{i}", True) for i in range(4)])
            cand = write("cand.jsonl", [rec(f"c{i}", True, tests_weakened=int(i == 0)) for i in range(4)])
            again = write("rerun.jsonl", [rec("c0", True)])
            out = io.StringIO()
            with redirect_stdout(out):
                code = ce.main(["gate", cand, "--baseline", base, "--reruns", again])
            self.assertEqual(code, 0)
            self.assertIn("rerun: c0 weakened a test in its first run; its rerun was clean", out.getvalue())


class TestReport(unittest.TestCase):
    def test_baseline_paths_name_no_home_folder(self):
        self.assertEqual(ce.shown(ce.HERE / "results" / "x.jsonl"), "evals/results/x.jsonl")
        self.assertEqual(ce.shown("/somewhere/private/base.jsonl"), "base.jsonl")


class TestRun(unittest.TestCase):
    def test_dry_run_starts_nothing(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = ce.main(["run", "--tier", "smoke", "--herd-tag", "HEAD", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("tier smoke: 8 cases", out.getvalue())

    def test_an_open_model_overrides_the_tier_settings_and_reaches_suite(self):
        out = io.StringIO()
        orig = ce.subprocess.run
        calls = []

        def fake(argv, **kw):
            if not str(argv[1]).endswith("suite.py"):
                return orig(argv, **kw)
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0)
        ce.subprocess.run = fake
        try:
            with redirect_stdout(out):
                code = ce.main(["run", "--tier", "smoke", "--herd-tag", "HEAD", "--dry-run", "--model",
                                "qwen/qwen4-35b-a3b", "--herd-models", "qwen4-35b-a3b", "--jobs", "1",
                                "--usd-per-run", "50", "--timeout", "3600"])
        finally:
            ce.subprocess.run = orig
        self.assertEqual(code, 0)
        self.assertIn("budget 50.0 USD per run", out.getvalue())
        self.assertEqual(len(calls), 2)
        for argv in calls:
            self.assertEqual(argv[argv.index("--model") + 1], "qwen/qwen4-35b-a3b")
            self.assertEqual(argv[argv.index("--herd-models") + 1], "qwen4-35b-a3b")
            self.assertEqual(argv[argv.index("--jobs") + 1], "1")
            self.assertEqual(argv[argv.index("--timeout") + 1], "3600")
            self.assertTrue(argv[argv.index("--out") + 1].endswith("-qwen_qwen4-35b-a3b.jsonl"))


if __name__ == "__main__":
    unittest.main()
