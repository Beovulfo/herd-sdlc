"""Score stored bug-track runs with the behaviour scorers, without a model: free, and the same answer every time.

  python3 evals/stored.py ROOT --herd-version V --out DIR [--records FILE ...] [--overwrite]

ROOT holds one folder per case, named by the case id. In it, each run is run-N.jsonl (the stream-json log) beside
either rN/ (the run's .herd copied out after a suite run) or run-N/work/ (a suite run root as the runs left it).
Every eval that sets ANY_RUN = True is scored on every run: those scorers read only generic Herd state (herd init
ran, red before the first code edit, a passing herd done, human criteria kept word for word), so their verdict does
not depend on their own fixture.

DIR gets <eval>.json for each eval (the evals/run.py result shape, mode "stored", so `suite.py import-behaviour`
reads it) and README.md: each eval's pass rate, split by the outcome the suite records give each run (resolved,
false done, not done) when --records names them. For a history case whose prompt has a "Behaviour the hidden tests
check" section, coverage.json and README.md also give the criteria coverage of each run (evals/coverage.py).
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals import coverage  # noqa: E402
from evals.registry import RegistryError, load_evals  # noqa: E402
from evals.run import Refused, ScorerFault, check_version, score  # noqa: E402
from evals.runs import Run  # noqa: E402

LOG = re.compile(r"run-([0-9]+)\.jsonl")
OUTCOMES = ("resolved", "false done", "not done")
HISTORY = ROOT / "examples" / "herd-history"


def stored_runs(root):
    """[(case, rep, Run)] for every run under root, in case and run order. Refused when there is none, or when a log
    has no state folder beside it."""
    root = Path(root)
    if not root.is_dir():
        raise Refused(f"{root} is not a folder")
    found = []
    for case in sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink()):
        for log in sorted(case.iterdir(), key=lambda p: p.name):
            m = LOG.fullmatch(log.name)
            if not m:
                continue
            rep = int(m.group(1))
            work = next((w for w in (case / f"r{rep}", case / f"run-{rep}" / "work") if w.is_dir()), None)
            if work is None:
                raise Refused(f"{log} has neither r{rep}/ nor run-{rep}/work/ beside it")
            found.append((case.name, rep, Run(log, work)))
    if not found:
        raise Refused(f"{root} holds no case folder with a run-N.jsonl")
    return found


def outcome(record):
    """resolved, false done or not done, from one suite record (None when there is none)."""
    if record is None:
        return None
    if record.get("passed"):
        return "resolved"
    return "false done" if record.get("herd_done") else "not done"


def read_records(files):
    """{(instance, rep): record} from suite record files (JSON lines)."""
    out = {}
    for path in files:
        for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                raise Refused(f"{path} line {n} is not JSON") from None
            if isinstance(rec, dict) and "instance" in rec:
                out[(rec["instance"], int(rec.get("rep", 1)))] = rec
    return out


def prompts():
    """{case id: prompt text} for the history cases (examples/herd-history/instances.json)."""
    out = {}
    for e in json.loads((HISTORY / "instances.json").read_text(encoding="utf-8")):
        path = HISTORY / e["prompt"]
        if path.is_file():
            out[e["id"]] = path.read_text(encoding="utf-8")
    return out


def coverage_rows(runs, records):
    """One row per run whose case prompt has hidden-test bullets: case, run, outcome, covered, bullets, per bullet."""
    texts, rows = prompts(), []
    for case, rep, run in runs:
        got = coverage.coverage(texts.get(case, ""), run.herd_tasks())
        if got is None:
            continue
        hit, total, per = got
        rows.append({"case": case, "run": rep, "outcome": outcome(records.get((case, rep))), "covered": hit,
                     "bullets": total, "per_bullet": [{"bullet": b, "covered": c, "literals": [lf, lt],
                                                       "words": [wf, wt]} for b, c, lf, lt, wf, wt in per]})
    return rows


def coverage_section(rows):
    if not rows:
        return []
    lines = ["", "## Criteria coverage", "",
             "Share of the bullets under \"Behaviour the hidden tests check\" in the case prompt that the run's "
             "criteria name (evals/coverage.py: a proxy that counts literals and words, it does not judge meaning).",
             "", "| Outcome | Runs | Mean coverage |", "| --- | --- | --- |"]
    for o in (*OUTCOMES, None):
        got = [r["covered"] / r["bullets"] for r in rows if r["outcome"] == o]
        if got:
            lines.append(f"| {o or 'n/a'} | {len(got)} | {100 * sum(got) / len(got):.0f}% |")
    lines += ["", "| Case | Run | Outcome | Covered |", "| --- | --- | --- | --- |"]
    lines += [f"| {r['case']} | {r['run']} | {r['outcome'] or 'n/a'} | {r['covered']}/{r['bullets']} |" for r in rows]
    return lines


def rate(rows):
    return f"{sum(r['passed'] for r in rows)}/{len(rows)}" if rows else "n/a"


def readme(version, evals, results, records, cover=()):
    lines = [f"# Behaviour scorers on stored runs, Herd {version}", "",
             "Written by `python3 evals/stored.py`: each eval that holds for any Herd run (ANY_RUN), scored on stored "
             "bug-track runs. No model ran. Pass counts, overall and by the run's outcome in the suite records.", "",
             "| Eval | All runs | " + " | ".join(o.capitalize() for o in OUTCOMES) + " |",
             "| --- | --- |" + " --- |" * len(OUTCOMES)]
    for ev in evals:
        rows = results[ev.name]
        cells = [rate([r for r in rows if r.get("outcome") == o]) for o in OUTCOMES]
        lines.append(f"| {ev.name} | {rate(rows)} | " + " | ".join(cells) + " |")
    lines += ["", "## Runs", "", "| Case | Run | Outcome | " + " | ".join(ev.name for ev in evals) + " |",
              "| --- | --- | --- |" + " --- |" * len(evals)]
    first = results[evals[0].name]
    for i, row in enumerate(first):
        marks = ["pass" if results[ev.name][i]["passed"] else "fail" for ev in evals]
        lines.append(f"| {row['case']} | {row['run']} | {row.get('outcome') or 'n/a'} | " + " | ".join(marks) + " |")
    lines += coverage_section(cover)
    if not records:
        lines += ["", "No suite records were given, so no run has an outcome."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("root")
    ap.add_argument("--herd-version", required=True, help="the Herd version the stored runs used")
    ap.add_argument("--out", required=True, help="folder for <eval>.json and README.md")
    ap.add_argument("--records", nargs="*", default=[], help="suite record files (JSON lines) of the same runs")
    ap.add_argument("--overwrite", action="store_true")
    ns = ap.parse_args(argv)
    try:
        check_version(ns.herd_version, "--herd-version")
        evals = [ev for ev in load_evals(HERE).values() if ev.any_run]
        if not evals:
            raise Refused("no eval sets ANY_RUN = True")
        runs = stored_runs(ns.root)
        records = read_records(ns.records)
        out = Path(ns.out)
        if not ns.overwrite and any((out / f"{ev.name}.json").exists() for ev in evals):
            raise Refused(f"{out} already holds results: give --overwrite to replace them")
        results = {}
        for ev in evals:
            rows = []
            for case, rep, run in runs:
                passed, detail = score(ev, run)
                rows.append({"run": len(rows) + 1, "case": case, "rep": rep, "passed": passed, "detail": detail,
                             "finished": run.result is not None, "ended": run.ended, "cost_usd": run.cost_usd,
                             "subtype": (run.result or {}).get("subtype"),
                             "outcome": outcome(records.get((case, rep)))})
            results[ev.name] = rows
    except (Refused, RegistryError, ValueError, OSError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    except ScorerFault as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    for ev in evals:
        rows = results[ev.name]
        passed = sum(r["passed"] for r in rows)
        record = {"eval": ev.name, "kind": ev.kind, "mode": "stored", "herd_version": ns.herd_version,
                  "herd_ref": None, "model": next((r.model for _, _, r in runs if r.model), None), "passed": passed,
                  "total": len(rows), "pass_rate": passed / len(rows), "cost_usd": 0.0, "runs": rows}
        (out / f"{ev.name}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"{ev.name}: {passed}/{len(rows)} passed")
    cover = coverage_rows(runs, records)
    if cover:
        (out / "coverage.json").write_text(json.dumps(cover, indent=2) + "\n", encoding="utf-8")
    (out / "README.md").write_text(readme(ns.herd_version, evals, results, records, cover), encoding="utf-8")
    print(f"results: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
