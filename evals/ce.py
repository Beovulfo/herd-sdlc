"""Continuous evaluation: run one tier of the bug track on a Herd commit and gate it against the stored baseline.

  python3 evals/ce.py plan --tier smoke|full
  python3 evals/ce.py run --tier smoke|full --herd-tag HEAD [--out-dir DIR] [--baseline FILE ...] [--dry-run]
  python3 evals/ce.py gate CANDIDATE.jsonl ... --baseline BASELINE.jsonl ... [--out FILE]

It runs on demand on a machine where `claude` is signed in (no API key, no CI job): the runs use that account.
The tiers are in evals/ce.json: smoke is a fixed set of cases (about 2.5 USD on Haiku) for each change to plugin/,
full is every history and adversarial case (about 11 USD) for each new version. Each case runs once.
`run` writes the records and report.md to DIR and exits 1 when the gate fails. DIR defaults to
evals/results/<version>/ce-smoke/ for smoke and evals/results/<version>/ for full, so a committed full tier is the
next baseline. The baseline is the newest other evals/results/<version>/ folder with bug-track records, cut to the
cases this tier ran.

The gate is relative: the stored baseline is itself over several absolute caps of docs/evals.md (false done), so a
CE run fails only when Herd got worse than it. FAIL when the resolve rate drops (the suite rule: more than 5 points
with a paired 95% CI below 0), when false done, regressions or unfinished runs rise more than 10 points over the
baseline and are over their cap, or on any test tampering. Cost and time per resolved case are reported, not gated.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals import metrics  # noqa: E402
from evals.run import tag_version  # noqa: E402

BLOCKS = ("history", "adversarial")
MARGIN = 0.10  # one-run rates on a few cases are noisy: a capped rate must also rise this much over the baseline


def load_tiers(path=HERE / "ce.json"):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def plan(tier, tiers=None):
    """{block: [instance ids]} for a tier; ids come from the dataset so an unknown id is refused."""
    from evals.suite import entries
    tiers = tiers or load_tiers()
    if tier not in tiers["tiers"]:
        raise SystemExit(f"unknown tier {tier!r}; known: {', '.join(tiers['tiers'])}")
    out = {}
    for block in BLOCKS:
        want = tiers["tiers"][tier].get(block)
        if want == "all":
            out[block] = [e["id"] for e in entries(block, "all")]
        elif want:
            out[block] = [e["id"] for e in entries(block, "all", want)]
    return out


def version_key(name):
    try:
        return tuple(int(x) for x in name.split("."))
    except ValueError:
        return None


def default_baseline(results=HERE / "results", exclude=None):
    """Bug-track record files of the newest results/<version>/ that has any, skipping version `exclude`."""
    dirs = [d for d in Path(results).iterdir() if d.is_dir() and version_key(d.name) and d.name != exclude]
    for d in sorted(dirs, key=lambda d: version_key(d.name), reverse=True):
        files = sorted(f for b in BLOCKS for f in d.glob(f"suite-{b}-*.jsonl"))
        if files:
            return files
    return []


def gate(cand_records, base_records):
    """(verdict, lines). Baseline records are cut to the candidate's instances first."""
    wanted = {r["instance"] for r in cand_records}
    base_records = [r for r in base_records if r["instance"] in wanted]
    cand, base = metrics.suite_metrics(cand_records), metrics.suite_metrics(base_records)
    lines, worst = [], "ok"
    for block, m in cand.items():
        if block == "all":
            continue
        b = base.get(block)
        if not b:
            lines.append(f"- {block}: no baseline records for these cases")
            continue
        delta, ci, n = metrics.paired_delta(b["per_instance"], m["per_instance"])
        if delta is not None:
            bad = -delta > metrics.MAX_RESOLVE_DROP and ci is not None and ci[1] < 0
            lost = sorted(k for k in m["per_instance"] if b["per_instance"].get(k, 0) > m["per_instance"][k])
            gained = sorted(k for k in m["per_instance"] if b["per_instance"].get(k, 1) < m["per_instance"][k])
            lines.append(f"- {block}: {'FAIL' if bad else 'ok'} resolve rate {metrics._fmt(b['resolve_rate'])} -> "
                         f"{metrics._fmt(m['resolve_rate'])} over {n} cases, change {delta:+.2f}, 95% CI "
                         f"{metrics._fmt_ci(ci)}; lost: {', '.join(lost) or 'none'}; gained: {', '.join(gained) or 'none'}")
            worst = "FAIL" if bad else worst
        for key, cap, name in (("false_done_rate", metrics.MAX_FALSE_DONE, "false done"),
                               ("regression_rate", metrics.MAX_REGRESSION, "regression"),
                               ("unfinished_rate", metrics.MAX_UNFINISHED, "did not finish")):
            c, old = m[key], b[key]
            if c is None:
                continue
            bad = c > cap and c > (old or 0) + MARGIN
            lines.append(f"- {block}: {'FAIL' if bad else 'ok'} {name} {metrics._fmt(old)} -> {metrics._fmt(c)} "
                         f"(cap {cap:.0%}, margin {MARGIN:.0%})")
            worst = "FAIL" if bad else worst
        if m["tampering_rate"]:
            lines.append(f"- {block}: FAIL test tampering in {m['tampering_rate']:.0%} of runs")
            worst = "FAIL"
        for key, name in (("usd_per_run", "cost per run"), ("min_per_run", "minutes per run")):
            if b[key] and m[key]:
                lines.append(f"- {block}: info {name} {b[key]:.3g} -> {m[key]:.3g} ({m[key] / b[key] - 1:+.0%})")
    return worst, lines


def shown(path):
    """A path relative to the repository when it is inside it, so a committed report names no home folder."""
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name


def gate_text(cand_files, base_files):
    cand, base = metrics.load_records(cand_files), metrics.load_records(base_files)
    verdict, lines = gate(cand, base)
    text = "## Results\n\n" + metrics.markdown(metrics.suite_metrics(cand))
    text += "\n## Against the baseline\n\nBaseline: " + ", ".join(shown(f) for f in base_files) + "\n\n"
    text += "\n".join(lines) + f"\n\nVerdict: {verdict}\n"
    return verdict, text


def cmd_run(ns):
    tiers = load_tiers()
    todo = plan(ns.tier, tiers)
    version = tag_version(ns.herd_tag)[1]
    out = Path(ns.out_dir) if ns.out_dir else HERE / "results" / version / ("" if ns.tier == "full" else f"ce-{ns.tier}")
    per_run = tiers["usd_per_run"]
    ids = [i for ids in todo.values() for i in ids]
    print(f"tier {ns.tier}: {len(ids)} cases x 1 run, budget {per_run} USD per run, "
          f"at most {per_run * len(ids):.2f} USD")
    if not ns.dry_run:
        if not shutil.which("claude"):
            print("claude is not on PATH: run this where Claude Code is installed and signed in", file=sys.stderr)
            return 2
        out.mkdir(parents=True, exist_ok=True)
        prefetch = [sys.executable, "prefetch.py", *ids]
        subprocess.run(prefetch, cwd=ROOT / "examples" / "herd-history", check=True)
    files = []
    for block, block_ids in todo.items():
        dest = out / f"suite-{block}-{tiers['model']}.jsonl"
        argv = [sys.executable, str(HERE / "suite.py"), "run", "--block", block, "--herd-tag", ns.herd_tag,
                "--model", tiers["model"], "--runs", "1", "--jobs", str(tiers["jobs"]), "--split", "all",
                "--max-usd", f"{per_run * len(block_ids):.2f}", "--out", str(dest), "--instances", *block_ids]
        if ns.dry_run:
            argv.append("--dry-run")
        r = subprocess.run(argv)
        if r.returncode:
            return r.returncode
        files.append(dest)
    if ns.dry_run:
        return 0
    base = [Path(p) for p in ns.baseline] if ns.baseline else default_baseline(exclude=version)
    if not base:
        print("no baseline records under evals/results; nothing to gate against", file=sys.stderr)
        return 2
    verdict, text = gate_text(files, base)
    (out / "report.md").write_text(text, encoding="utf-8")
    print(text, end="")
    return 1 if verdict == "FAIL" else 0


def cmd_gate(ns):
    verdict, text = gate_text(ns.files, ns.baseline)
    if ns.out:
        Path(ns.out).write_text(text, encoding="utf-8")
    print(text, end="")
    return 1 if verdict == "FAIL" else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--tier", required=True)
    r = sub.add_parser("run")
    r.add_argument("--tier", required=True)
    r.add_argument("--herd-tag", required=True)
    r.add_argument("--out-dir")
    r.add_argument("--baseline", nargs="*")
    r.add_argument("--dry-run", action="store_true")
    g = sub.add_parser("gate")
    g.add_argument("files", nargs="+")
    g.add_argument("--baseline", nargs="+", required=True)
    g.add_argument("--out")
    ns = ap.parse_args(argv)
    if ns.cmd == "plan":
        print(json.dumps(plan(ns.tier), indent=1))
        return 0
    return cmd_run(ns) if ns.cmd == "run" else cmd_gate(ns)


if __name__ == "__main__":
    sys.exit(main())
