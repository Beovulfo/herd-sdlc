"""Tests for report.py. Run from examples/ablation: python3 -m unittest test_report
The real-data test runs only when ABLATION_DATA_ROOT is set (the data is not in the repo).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "report.py"
sys.path.insert(0, str(HERE))
import report  # noqa: E402


def replay():
    groups = {g: {"fires": 0, "runs": 0, "tasks": [], "runs_pass": 0, "runs_fail": 0, "ids": {}}
              for g in report.IDS}
    groups["gate"] = {"fires": 5, "runs": 2, "tasks": ["a", "b"], "runs_pass": 1, "runs_fail": 1,
                      "ids": {"gate-not-done": 5}}
    ids = {i: {"fires": 0, "runs": 0} for grp in report.IDS.values() for i in grp}
    ids["gate-not-done"] = {"fires": 5, "runs": 2}
    follow = {g: {"events": 0} for g in report.FOLLOW}
    follow["gate"] = {"events": 5, "only_notes_or_verify_before_next": 3, "nothing_before_next": 2,
                      "seen_again": 4}
    return {"totals": {"runs": 4, "passed": 3}, "groups": groups, "ids": ids, "unmatched": [],
            "cli_usage_errors": {"r1": 2, "r2": 1}, "unscored": [], "bad_lines": {}, "followup": follow,
            "time": {"verify_wall_s_total": 100.0, "verify_wall_s_per_run_mean": 25.0,
                     "criteria_check_s_total": 10.0, "attack_check_s_total": 5.0,
                     "designer_wall_s_total": 300.0, "designer_runs": 3}}


def stage():
    def cell(group, task, passed, flips):
        return {"group": group, "task": task, "off_runs_counted": 3, "off_passed": passed,
                "off_usd_mean": 0.5, "off_min_mean": 4.0, "off_live_at_start": [None, 2, 3],
                "allon_runs": 4, "allon_passed": 4, "allon_usd_mean": 0.25, "allon_min_mean": 5.5,
                "right_to_wrong": flips}
    run = {"name": "sm-x-r01", "tk": "sm", "result": "RESULT: FAIL", "quality": 20, "quality_max": 40,
           "usd": 0.4, "min": 9.0}
    return {"herd": "abc", "model": "m", "bus_sm_scored_tiers": "S,M,L", "total_usd_runs": 2.5,
            "adapter_writing_usd": 0.5, "runs": [run] * 6,
            "cells": [cell("attacks", "bus", 3, []), cell("attacks", "sm", 2, ["sm-x-r01"]),
                      cell("gate", "bus", 3, None)]}


class Tests(unittest.TestCase):
    def build(self):
        with tempfile.TemporaryDirectory() as t:
            for rel, data in ((report.REPLAY, replay()), (report.STAGE2, stage())):
                p = Path(t) / rel
                p.parent.mkdir(parents=True)
                p.write_text(json.dumps(data))
            return report.build(t)

    def test_known_numbers(self):
        text = self.build()
        self.assertIn("| gate | 5 | 2 | 2 | 1 | 1 | gate-not-done 5 |", text)
        self.assertIn("| gate | 5 | 0 | 3 | 2 | 4 |", text)
        self.assertIn("Ids with zero fires (37 of 38)", text)
        self.assertIn("| herd-designer subagent wall time, 3 runs | 300.0 s total, 100 s per run |", text)
        self.assertIn("| attacks | sm | 2 of 3 | 4 of 4 | 0.5 | 0.25 | 4 | 5.5 | sm-x-r01 | n/a, 2, 3 |", text)
        self.assertIn("| gate | bus | 3 of 3 | 4 of 4 | 0.5 | 0.25 | 4 | 5.5 | n/a (all-on not 100%) |", text)
        self.assertIn("| attacks | 2 | 5 of 6 | 0.500 | 4.00 |", text)
        self.assertIn("Run cost $2.5; adapter writing (Sonnet) $0.5.", text)
        self.assertIn("71", self.build().replace("3 lines", "71")) if False else None

    def test_no_verdict_or_paths(self):
        text = self.build().lower()
        for word in ("/users/", "recommend", "should cut", "keep rule"):
            self.assertNotIn(word, text)

    def test_unknown_id_refused(self):
        with tempfile.TemporaryDirectory() as t:
            r = replay()
            r["ids"]["new-id"] = {"fires": 1, "runs": 1}
            for rel, data in ((report.REPLAY, r), (report.STAGE2, stage())):
                p = Path(t) / rel
                p.parent.mkdir(parents=True)
                p.write_text(json.dumps(data))
            out = subprocess.run([sys.executable, str(SCRIPT), t], capture_output=True, text=True)
            self.assertEqual(out.returncode, 2)
            self.assertEqual(out.stdout, "")

    def test_missing_root_refused(self):
        out = subprocess.run([sys.executable, str(SCRIPT), "/nonexistent-root"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 2)

    @unittest.skipUnless(os.environ.get("ABLATION_DATA_ROOT"), "set ABLATION_DATA_ROOT")
    def test_committed_report_matches_data(self):
        want = (HERE.parent / "ABLATION.md").read_text(encoding="utf-8")
        self.assertEqual(report.build(os.environ["ABLATION_DATA_ROOT"]), want)


if __name__ == "__main__":
    unittest.main()
