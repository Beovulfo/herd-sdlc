#!/usr/bin/env python3
"""Write examples/ABLATION.md from the two finished ablation data sets (issue 242).

  python3 examples/ablation/report.py DATA_ROOT [--out FILE]

DATA_ROOT holds the stage 1 replay and the stage 2 live legs at fixed relative paths (below).
Every number in the report is read or summed from those two JSON files. No verdict.
Standard library only.
"""
import argparse
import json
import sys
from pathlib import Path

REPLAY = "agent-kennel/runs/collie/replay-242/replay.json"
STAGE2 = "herd-bench/m6/ablation-stage2.json"

# Rule group of each refusal id, in the order of issue 241. replay.json lists groups only for ids that fired.
IDS = {
    "evidence": ["no-evidence", "stale-evidence", "criterion-failing", "no-passing-criterion"],
    "red-first": ["red-files-lost", "red-not-proven", "red-not-met", "red-code-before"],
    "human-criteria": ["human-criterion-changed", "human-check-changed", "human-not-verbatim"],
    "design-inputs": ["required-empty", "coverage-empty", "inputs-left"],
    "attacks": ["attack-unrun", "attack-incomplete", "program-missing", "other-reading-na",
                "first-verify-attacks"],
    "second-look": ["answers-missing", "design-wrong-model", "design-stopped", "design-missing",
                    "first-verify-answers"],
    "owned-cases": ["owned-unconfirmed", "owned-cases-guard"],
    "guard": ["guard-herd-state", "guard-session-log", "guard-herd-plugin", "guard-hook-command",
              "guard-command", "guard-protected-path", "background-agent"],
    "gate": ["gate-no-init", "gate-done-pending", "gate-not-done", "gate-state-unreadable"],
    "commit": ["done-uncommitted"],
}
FOLLOW = ("attacks", "evidence", "second-look", "red-first", "human-criteria", "guard", "gate", "owned-cases")


class Refused(Exception):
    pass


def load(root, rel):
    path = Path(root) / rel
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Refused(f"cannot read {rel}: {e}")


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out


def num(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def stage1(d):
    groups, ids = d["groups"], d["ids"]
    all_ids = [i for g in IDS.values() for i in g]
    if set(all_ids) != set(ids) or set(IDS) != set(groups):
        raise Refused("replay.json ids or groups differ from the known rule groups")
    t = d["totals"]
    L = [f"## Stage 1: replay of {t['runs']} recorded Herd 0.18.1 runs", "",
         f"{t['runs']} runs, {t['passed']} passed the hidden verifier, {t['runs'] - t['passed']} failed. "
         "No model calls. A fire is one refusal text in one tool result or Stop-hook message; the same "
         "problem shown at the Stop gate and again at `herd done` counts twice. Stop-gate messages also "
         "fire the group of each problem inside them (evidence, attacks), plus gate.", "",
         "### Fires per rule group", ""]
    rows = []
    for g in IDS:
        x = groups[g]
        fired = ", ".join(f"{i} {n}" for i, n in x["ids"].items())
        rows.append((g, x["fires"], x["runs"], len(x["tasks"]), x["runs_pass"], x["runs_fail"], fired))
    L += table(["Group", "Fires", "Runs with a fire", "Tasks", "Runs pass", "Runs fail",
                "Ids that fired (count)"], rows)
    L += ["", "### Fires per refusal id", ""]
    L += table(["Id", "Group", "Fires", "Runs"],
               [(i, g, ids[i]["fires"], ids[i]["runs"]) for g, grp in IDS.items() for i in grp])
    zero = [i for grp in IDS.values() for i in grp if ids[i]["fires"] == 0]
    zg = [g for g in IDS if groups[g]["fires"] == 0]
    L += ["", "### Zero fires", "", f"Groups: {', '.join(zg)}.", "",
          f"Ids with zero fires ({len(zero)} of {len(all_ids)}): {', '.join(zero)}.", "",
          "### After the refusal", "",
          "Per fire: did an Edit, Write, NotebookEdit or `git commit` occur before the same id fired "
          "again (or the run ended)? Only note/verify: the agent logged an attack or re-ran. Nothing: "
          "the next call did not edit, note or verify.", ""]
    f = d["followup"]
    L += table(["Group", "Fires", "Edit or commit before next same-id fire", "Only note/verify",
                "Nothing", "Same id fired again later"],
               [(g, f[g]["events"], f[g].get("changed_code_or_commit_before_next_same_id", 0),
                 f[g].get("only_notes_or_verify_before_next", 0), f[g].get("nothing_before_next", 0),
                 f[g].get("seen_again", 0)) for g in FOLLOW])
    tm = d["time"]
    L += ["", "### Time in Herd checks", "",
          f"Totals over {t['runs']} runs. Final evidence.json holds only the last verify's seconds, so "
          "earlier verifies are in the wall-time row only.", ""]
    L += table(["Measure", "Value", "Group it belongs to"], [
        ("`herd verify` Bash call wall time", f"{tm['verify_wall_s_total']} s total, "
         f"{tm['verify_wall_s_per_run_mean']} s per run", "evidence, red-first, attacks (not separable)"),
        ("Criterion check seconds in final evidence.json", f"{tm['criteria_check_s_total']} s", "evidence"),
        ("Attack check seconds in final evidence.json", f"{tm['attack_check_s_total']} s", "attacks"),
        (f"herd-designer subagent wall time, {tm['designer_runs']} runs",
         f"{tm['designer_wall_s_total']} s total, "
         f"{tm['designer_wall_s_total'] / tm['designer_runs']:.0f} s per run",
         "second-look (includes the design work itself)")])
    usage = sum(d["cli_usage_errors"].values())
    L += ["", "### Coverage limits", "",
          f"- All {t['runs']} 0.18.1 Herd runs parsed ({sum(d['bad_lines'].values())} bad JSON lines); "
          f"{len(d['unscored'])} without a verifier score. Other plugin versions excluded. Haiku herd runs only.",
          f"- Unmatched refusal-shaped messages: {len(d['unmatched'])}. Not counted as refusals: {usage} "
          f"lines beginning `herd: ` in {len(d['cli_usage_errors'])} runs (CLI usage errors).",
          "- Refusals are matched by message text in Bash results of commands that mention herd, "
          "Stop-hook feedback and `Herd guard` denials. Design-hook feedback seen only inside the "
          "designer subagent (answers-missing, design-wrong-model, design-stopped) cannot be seen.",
          "- `herd done` and `herd status` print the same problem list; both count as fires.",
          "- Fire counts depend on the wording in the replay branch matching 0.18.1.",
          "- Evidence group: a failing criterion fires whenever the code is still wrong, so counting it "
          "as a rule effect overstates it.",
          "- A replay has no run without the rule, so a changed outcome cannot be read from the logs. "
          "A fire on a failed run does not show the rule caused the failure, and a fire on a passed run "
          "does not show the pass depended on it.",
          "- Skill text shapes behaviour without leaving refusal records; its effect and token cost "
          "are not measured here. Run times are single recordings, not controlled."]
    return L


def stage2(d):
    cells, runs = d["cells"], d["runs"]
    L = ["## Stage 2: live legs, one rule group off", "",
         f"Herd {d['herd']}, `run_leg.py --rule-off GROUP`, {d['model']}, {len(runs)} live runs "
         f"in {len(cells)} cells of 3. All-on is the recorded 0.18.1 runs of the same task, not re-run. "
         f"bus and sm: {d['bus_sm_scored_tiers']}. For swe and ref tasks all-on is the recorded venv runs.",
         "", "### Per group and task", ""]
    rows = []
    for c in cells:
        r2w = c["right_to_wrong"]
        flip = "n/a (all-on not 100%)" if r2w is None else ", ".join(r2w) or "none"
        live = ", ".join("n/a" if x is None else str(x) for x in c["off_live_at_start"])
        rows.append((c["group"], c["task"], f"{c['off_passed']} of {c['off_runs_counted']}",
                     f"{c['allon_passed']} of {c['allon_runs']}", num(c["off_usd_mean"]),
                     num(c["allon_usd_mean"]), num(c["off_min_mean"]), num(c["allon_min_mean"]),
                     flip, live))
    L += table(["Group off", "Task", "Off: passed", "All-on: passed", "Off $ per run", "All-on $ per run",
                "Off min per run", "All-on min per run", "Right-to-wrong runs", "Live runs at start"], rows)
    L += ["", "### Per group totals", ""]
    rows = []
    for g in dict.fromkeys(c["group"] for c in cells):
        cs = [c for c in cells if c["group"] == g]
        n = sum(c["off_runs_counted"] for c in cs)
        usd = sum(c["off_usd_mean"] * c["off_runs_counted"] for c in cs) / n
        mins = sum(c["off_min_mean"] * c["off_runs_counted"] for c in cs) / n
        rows.append((g, len(cs), f"{sum(c['off_passed'] for c in cs)} of {n}", f"{usd:.3f}", f"{mins:.2f}"))
    L += table(["Group off", "Tasks", "Passed", "$ per run (mean of cells)", "Min per run (mean of cells)"], rows)
    flips = [r for r in runs if r["name"] in {n for c in cells for n in c["right_to_wrong"] or []}]
    L += ["", "### Right-to-wrong runs", "",
          "A run that failed with the group off, on a task where every recorded all-on run passed.", ""]
    if flips:
        L += table(["Run", "Task", "Result", "Quality", "$", "Min"],
                   [(r["name"], r["tk"], r["result"], f"{r['quality']}/{r['quality_max']}", num(r["usd"]),
                     num(r["min"])) for r in flips])
    else:
        L.append("None.")
    ad = d["adapter_writing_usd"]
    L += ["", "### Cost", "",
          f"Run cost ${num(d['total_usd_runs'])}; adapter writing (Sonnet) ${num(ad)}.", "",
          "### Caveats", "",
          "- Minutes are wall clock on a shared machine. The last column of the first table is the number "
          "of other live runs when each off run started (n/a: not recorded). Minutes are not load-corrected.",
          "- The bus and sm legs run through a per-run adapter written by Sonnet (cost above). The only "
          f"right-to-wrong run is an sm run ({', '.join(r['name'] for r in flips) or 'none'}); its failure "
          "may come from the adapter, and the data does not separate that from the rule being off."]
    return L


def build(root):
    L = ["# Ablation: one rule group off (issue 242)", "",
         "Raw data, no keep or cut verdict. Regenerate with "
         "`python3 examples/ablation/report.py DATA_ROOT --out examples/ABLATION.md`; "
         "every number is read or summed from `replay.json` (stage 1) and `ablation-stage2.json` (stage 2).",
         ""]
    L += stage1(load(root, REPLAY)) + [""] + stage2(load(root, STAGE2))
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("root")
    p.add_argument("--out")
    a = p.parse_args(argv)
    try:
        text = build(a.root)
    except (Refused, KeyError) as e:
        print(f"report.py: refused: {e}", file=sys.stderr)
        return 2
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
