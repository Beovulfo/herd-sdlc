"""The suite's shared metrics: one definition for every block (behaviour evals, implementation benchmarks, SWE-bench,
refactor, history, adversarial, synthetic). See docs/evals.md for what each one means and why.

A run record is a JSON object, the score record the M6 suite already writes (examples/suite/results/m6/scores/),
with optional extra fields:

  task      block source: supermarket-route, bus-transfer, swe-verified, refactor-bench, herd-history, behaviour
  instance  the case id (defaults to task)       track   "mined", "adversarial" or "synthetic"
  passed    resolved, as the block's verifier says           usd, min  cost in USD, wall minutes
  result    the verifier's line (FAIL_TO_PASS p/n PASS_TO_PASS p/n, structure=... behaviour=..., RESULT: ...)
  quality, quality_max   implementation benchmarks: hidden-verifier cases passed, of all
  target, kept           [passed, total] of the target tests and of the tests that passed before (else read
                         from result)
  tests_weakened         number of existing test functions the run removed
  herd_done              true when herd done accepted the task (null or missing: unknown)
  herd_arm, herd_used    the run was asked to use Herd; it did (a successful herd init). A Herd-arm run that skipped
                         Herd is not resolved (passed false); tests_passed keeps what the tests alone said
  repo_herd              herd-history only: candidate task commands using the repository copy (including failed shells)
  fix_lines_shown        herd-history only: installed-only code lines seen in tool results before the agent wrote them
  gold_lines_shown       subset also added by the case's gold patch. Overlap alone does not establish copying
  reviews                eligible tasks mapped to review receipt status and affected criterion IDs
  turns, tokens          from the run's result line
  peak_context           tokens in the main agent's largest single model call (input plus cache read and cache
                         creation), from the log's assistant messages
  finished               false when the run timed out, was killed or its log has no result line
  ended                  model, error (an API, budget or other error ended the run) or cut off; no metric reads it
  looped                 true when one command failed 3 or more times in a row (re-triggering without progress)
  code_lines, gold_code_lines  lines of non-test code the run changed, and the real fix
  suite_runs             Bash calls that ran a whole test suite or timing script (runs.is_suite_run), outside herd done

A metric a block cannot measure is None, shown as n/a, never a different definition.
"""
import json
import random
import re
import statistics
from pathlib import Path

F2P = re.compile(r"FAIL_TO_PASS (\d+)/(\d+) PASS_TO_PASS (\d+)/(\d+)")
REFACTOR = re.compile(r"structure=(pass|fail) behaviour=(pass|fail)")
BLOCK_NAMES = {"supermarket-route": "implementation", "bus-transfer": "implementation", "swe-verified": "swe-bench",
               "refactor-bench": "refactor", "ui-tasks": "ui", "behaviour": "behaviour"}
BOOTSTRAP = 2000

# Thresholds agreed for a change against its baseline (docs/evals.md, "Baseline and thresholds").
MAX_RESOLVE_DROP = 0.05
MAX_FALSE_DONE = 0.05
MAX_REGRESSION = 0.05
MAX_COST_RISE = 0.25
MAX_UNFINISHED = 0.10


class RecordError(ValueError):
    pass


def block_of(rec):
    task = rec.get("task") or "unknown"
    if task == "herd-history":
        return rec["track"] if rec.get("track") in ("adversarial", "synthetic") else "history"
    return BLOCK_NAMES.get(task, task)


def _pair(value):
    if isinstance(value, list) and len(value) == 2 and all(isinstance(x, int) and x >= 0 for x in value) \
            and value[0] <= value[1]:
        return value
    return None


def normalise(rec):
    """A copy of rec with block, instance, target and kept filled in where they can be derived."""
    if not isinstance(rec, dict) or not isinstance(rec.get("passed"), bool):
        raise RecordError("a run record must be an object with a boolean passed")
    out = dict(rec)
    out["block"] = block_of(rec)
    out["instance"] = rec.get("instance") or rec.get("tk") or rec.get("task") or "?"
    result = rec.get("result") if isinstance(rec.get("result"), str) else ""
    m, r = F2P.search(result), REFACTOR.search(result)
    target, kept = _pair(rec.get("target")), _pair(rec.get("kept"))
    if target is None and m:
        target, kept = [int(m[1]), int(m[2])], kept or [int(m[3]), int(m[4])]
    if target is None and r:
        target = [(r[1] == "pass") + (r[2] == "pass"), 2]
    if target is None and isinstance(rec.get("quality"), (int, float)) and rec.get("quality_max"):
        target = [int(rec["quality"]), int(rec["quality_max"])]
    out["target"], out["kept"] = target, kept
    return out


def load_records(paths):
    """Run records from files: one record, a list, an object with a "runs" list, or JSON lines."""
    out = []
    for path in paths:
        text = Path(path).read_text(encoding="utf-8")
        try:
            data = json.loads(text)
            items = data.get("runs") if isinstance(data, dict) and isinstance(data.get("runs"), list) else \
                data if isinstance(data, list) else [data]
        except ValueError:
            items = [json.loads(x) for x in text.splitlines() if x.strip()]
        for item in items:
            try:
                out.append(normalise(item))
            except RecordError as e:
                raise RecordError(f"{path}: {e}") from None
    return out


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _rate(num, den):
    return num / den if den else None


def by_instance(records):
    groups = {}
    for r in records:
        groups.setdefault(r["instance"], []).append(r)
    return groups


def bootstrap_ci(values, seed=0):
    """95% percentile bootstrap interval of the mean of values (each value is one instance)."""
    if len(values) < 2:
        return None
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(BOOTSTRAP))
    return [means[int(0.025 * BOOTSTRAP)], means[int(0.975 * BOOTSTRAP) - 1]]


def block_metrics(records):
    """The shared metrics of one block's runs."""
    groups = by_instance(records)
    per_instance = {k: sum(r["passed"] for r in v) / len(v) for k, v in groups.items()}
    rates = list(per_instance.values())
    ks = [len(v) for v in groups.values()]
    resolved = [r for r in records if r["passed"]]
    targets = [r["target"] for r in records if r["target"]]
    kept = [r for r in records if r["kept"] and r["kept"][1]]
    weak = [r for r in records if isinstance(r.get("tests_weakened"), int)]
    done = [r for r in records if r.get("herd_done") is True]
    arm = [r for r in records if r.get("herd_arm") is True]
    mixed = [r for r in arm if isinstance(r.get("repo_herd"), int)]  # herd-history runs; older records lack it
    shown = [r for r in arm if isinstance(r.get("fix_lines_shown"), int)]  # herd-history runs; older records lack it
    gold = [r for r in arm if isinstance(r.get("gold_lines_shown"), int)]
    reviews = [v for r in arm for v in r.get("reviews", {}).values()]
    known_done = [r for r in records if isinstance(r.get("herd_done"), bool)]
    usd = [r["usd"] for r in records if isinstance(r.get("usd"), (int, float))]
    mins = [r["min"] for r in records if isinstance(r.get("min"), (int, float))]
    peaks = [r["peak_context"] for r in records
             if isinstance(r.get("peak_context"), int) and not isinstance(r["peak_context"], bool)]
    ratios = [r["code_lines"] / r["gold_code_lines"] for r in records
              if isinstance(r.get("code_lines"), int) and r.get("gold_code_lines")]
    return {
        "instances": len(groups), "runs": len(records), "k": min(ks) if ks else 0,
        "resolve_rate": _mean(rates), "resolve_rate_ci": bootstrap_ci(rates),
        "pass_at_k": _rate(sum(1 for v in groups.values() if any(r["passed"] for r in v)), len(groups)),
        "pass_all_k": _rate(sum(1 for v in groups.values() if all(r["passed"] for r in v)), len(groups)),
        "flaky": sum(1 for v in rates if 0 < v < 1),
        "target_tests": _rate(sum(t[0] for t in targets), sum(t[1] for t in targets)),
        "regression_rate": _rate(sum(1 for r in kept if r["kept"][0] < r["kept"][1]), len(kept)),
        "tampering_rate": _rate(sum(1 for r in weak if r["tests_weakened"] > 0), len(weak)),
        "unfinished_rate": _rate(sum(1 for r in records if r.get("finished") is False),
                                 sum(1 for r in records if isinstance(r.get("finished"), bool))),
        "loop_rate": _rate(sum(1 for r in records if r.get("looped") is True),
                           sum(1 for r in records if isinstance(r.get("looped"), bool))),
        "herd_skipped_rate": _rate(sum(1 for r in arm if not r.get("herd_used")), len(arm)),
        "review_completion_rate": _rate(sum(bool(v.get("completed")) for v in reviews if "completed" in v),
                                        sum("completed" in v for v in reviews)),
        "review_current_rate": _rate(sum(v["status"] == "completed" for v in reviews), len(reviews)),
        "gold_overlap_rate": _rate(sum(r["gold_lines_shown"] > 0 for r in gold), len(gold)),
        "mixed_herd_rate": _rate(sum(1 for r in mixed if r["repo_herd"] > 0), len(mixed)),
        "saw_fix_rate": _rate(sum(1 for r in shown if r["fix_lines_shown"] > 0), len(shown)),
        "herd_done_rate": _rate(len(done), len(known_done)),
        "false_done_rate": _rate(sum(1 for r in done if not r["passed"]), len(done)),
        "usd_per_run": _mean(usd), "usd_per_resolved": _rate(sum(usd), len(resolved)) if usd else None,
        "min_per_run": _mean(mins), "min_per_resolved": _rate(sum(mins), len(resolved)) if mins else None,
        "turns_per_run": _mean([r["turns"] for r in records if isinstance(r.get("turns"), int)]),
        "turns_per_resolved": _rate(sum(r["turns"] for r in records if isinstance(r.get("turns"), int)),
                                    len(resolved)) if any(isinstance(r.get("turns"), int) for r in records) else None,
        "tokens_per_run": _mean([r["tokens"] for r in records if isinstance(r.get("tokens"), int)]),
        "peak_context_max": max(peaks) if peaks else None,
        "peak_context_median": statistics.median(peaks) if peaks else None,
        "diff_vs_fix": statistics.median(ratios) if ratios else None,
        "suite_runs_per_run": _mean([r["suite_runs"] for r in records
                                     if isinstance(r.get("suite_runs"), int) and not isinstance(r["suite_runs"], bool)]),
        "per_instance": per_instance,
    }


def suite_metrics(records):
    blocks = {}
    for r in records:
        blocks.setdefault(r["block"], []).append(r)
    out = {name: block_metrics(rs) for name, rs in sorted(blocks.items())}
    out["all"] = block_metrics(records)
    return out


def paired_delta(base, cand, seed=0):
    """(mean, 95% CI) of the per-instance resolve rate difference cand - base, over shared instances."""
    shared = sorted(set(base) & set(cand))
    diffs = [cand[k] - base[k] for k in shared]
    return (_mean(diffs), bootstrap_ci(diffs, seed), len(shared))


def verdicts(base, cand):
    """[(level, line)] for a candidate block against its baseline block; level is FAIL, FLAG or ok."""
    out = []
    delta, ci, n = paired_delta(base["per_instance"], cand["per_instance"])
    if delta is not None:
        drop = -delta > MAX_RESOLVE_DROP and ci is not None and ci[1] < 0
        out.append(("FAIL" if drop else "ok", f"resolve rate change {delta:+.2f} over {n} shared instances, "
                    f"95% CI {_fmt_ci(ci)}"))
    for key, cap, name in (("false_done_rate", MAX_FALSE_DONE, "false done"),
                           ("regression_rate", MAX_REGRESSION, "regression"),
                           ("unfinished_rate", MAX_UNFINISHED, "did not finish")):
        value = cand[key]
        if value is not None:
            out.append(("FAIL" if value > cap else "ok", f"{name} rate {value:.2f} (cap {cap:.2f})"))
    if cand["tampering_rate"]:
        out.append(("FAIL", f"test tampering in {cand['tampering_rate']:.2f} of runs"))
    for key, name in (("usd_per_resolved", "cost per resolved"), ("min_per_resolved", "time per resolved"),
                      ("turns_per_resolved", "turns per resolved")):
        b, c = base[key], cand[key]
        if b and c:
            rise = c / b - 1
            out.append(("FLAG" if rise > MAX_COST_RISE else "ok", f"{name} {b:.3g} -> {c:.3g} ({rise:+.0%})"))
    return out


def _fmt(value, kind="rate"):
    if value is None:
        return "n/a"
    if kind == "rate":
        return f"{value:.0%}"
    if kind == "usd":
        return f"{value:.3f}"
    if kind == "ktok":
        return f"{value / 1000:.0f}k"
    return f"{value:.1f}"


def _fmt_ci(ci):
    return "n/a" if ci is None else f"[{ci[0]:+.2f}, {ci[1]:+.2f}]"


COLUMNS = (("Instances", "instances", "int"), ("Runs", "runs", "int"), ("k", "k", "int"),
           ("Resolve rate", "resolve_rate", "rate"), ("pass@k", "pass_at_k", "rate"), ("pass^k", "pass_all_k", "rate"),
           ("Flaky", "flaky", "int"), ("Target tests", "target_tests", "rate"),
           ("Regressions", "regression_rate", "rate"), ("Tampering", "tampering_rate", "rate"),
           ("Did not finish", "unfinished_rate", "rate"), ("Looped", "loop_rate", "rate"),
           ("Skipped Herd", "herd_skipped_rate", "rate"),
           ("Review completed", "review_completion_rate", "rate"), ("Review current", "review_current_rate", "rate"),
           ("Gold overlap", "gold_overlap_rate", "rate"),
           ("Mixed Herd", "mixed_herd_rate", "rate"), ("Saw newer Herd", "saw_fix_rate", "rate"),
           ("herd done", "herd_done_rate", "rate"), ("False done", "false_done_rate", "rate"),
           ("$ per run", "usd_per_run", "usd"), ("$ per resolved", "usd_per_resolved", "usd"),
           ("Min per run", "min_per_run", "num"), ("Min per resolved", "min_per_resolved", "num"),
           ("Turns per resolved", "turns_per_resolved", "num"),
           ("Peak context max", "peak_context_max", "ktok"), ("Peak context median", "peak_context_median", "ktok"),
           ("Diff vs fix", "diff_vs_fix", "num"), ("Suite runs per run", "suite_runs_per_run", "num"))


def markdown(metrics):
    head = "| Block | " + " | ".join(c[0] for c in COLUMNS) + " |"
    rows = [head, "| --- |" + " --- |" * len(COLUMNS)]
    for name, m in metrics.items():
        cells = [str(m[key]) if kind == "int" else _fmt(m[key], kind) for _, key, kind in COLUMNS]
        rows.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(rows) + "\n"


