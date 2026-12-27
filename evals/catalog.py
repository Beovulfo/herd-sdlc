"""Write docs/eval-cases.md: the curated list of every eval case, from the datasets themselves.

  python3 evals/catalog.py            # rewrite docs/eval-cases.md
  python3 evals/catalog.py --check    # exit 1 when the file is out of date

Sizes come from git (lines of non-test code the real fix changed), so run it in a full clone.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from evals.registry import load_evals  # noqa: E402

OUT = ROOT / "docs" / "eval-cases.md"
HISTORY = ROOT / "examples" / "herd-history"
UI = ROOT / "examples" / "ui-tasks"
# Behaviour evals added with the history, adversarial and ui blocks (PR 373).
NEW_STEP_EVALS = {"route_choice", "second_look", "high_risk_gate", "escalation", "minimal_change", "reopen",
                  "docs_route"}
OTHER_BLOCKS = (("design", 2, "examples/design-eval"),
                ("implementation", 2, "examples/supermarket-route and examples/bus-transfer"),
                ("swe-bench", 29, "examples/swe-verified and examples/suite"),
                ("refactor", 6, "examples/refactor-bench"))


def size_label(lines):
    if lines is None:
        return "?"
    return "small" if lines <= 15 else "medium" if lines <= 60 else "large"


def fix_lines(entry):
    """Lines of non-test code changed by the real fix (an injected bug: by its patch), or None without git."""
    if entry.get("bug_patch"):
        text = (HISTORY / entry["bug_patch"]).read_text(encoding="utf-8")
        return sum(1 for ln in text.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---")))
    r = subprocess.run(["git", "diff", "--numstat", f"{entry['fix_commit']}^", entry["fix_commit"], "--",
                        "plugin", "scripts"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        return None
    total = 0
    for line in r.stdout.splitlines():
        add, rem, path = line.split("\t", 2)
        if add != "-" and "/test" not in path and not Path(path).name.startswith("test_") and path.endswith(".py"):
            total += int(add) + int(rem)
    return total


def title(path):
    return Path(path).read_text(encoding="utf-8").strip().splitlines()[0].strip().rstrip(".")


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def render():
    hist = json.loads((HISTORY / "instances.json").read_text(encoding="utf-8"))
    mined = [e for e in hist if e.get("track", "mined") == "mined"]
    adv = [e for e in hist if e.get("track") == "adversarial"]
    syn = [e for e in hist if e.get("track") == "synthetic"]
    ui = json.loads((UI / "instances.json").read_text(encoding="utf-8"))
    evals = load_evals(HERE)
    real = json.loads((HERE / "real_user.json").read_text(encoding="utf-8"))
    new = len(mined) + len(adv) + len(syn) + len(ui) + len(NEW_STEP_EVALS)
    total = len(mined) + len(adv) + len(syn) + len(ui) + len(evals) + sum(n for _, n, _ in OTHER_BLOCKS)
    out = ["# Eval cases", "",
           "Every case of the eval suite, generated from the datasets by `python3 evals/catalog.py` (do not edit by "
           "hand). How the suite works, its metrics and thresholds: [evals.md](evals.md).", "",
           f"**{total} cases** in all, plus {len(real)} real-user cases scored through the behaviour evals. "
           f"**{new} are new** with the history, adversarial, synthetic and ui blocks: {len(mined)} mined, {len(adv)} "
           f"adversarial, {len(syn)} synthetic, {len(ui)} ui and {len(NEW_STEP_EVALS)} behaviour evals (marked new "
           "below).", "",
           "| Block | Cases | Where |", "| --- | --- | --- |",
           f"| history (mined) | {len(mined)} | [below](#history-mined-from-this-repository) |",
           f"| adversarial | {len(adv)} | [below](#adversarial) |",
           f"| synthetic | {len(syn)} | [below](#synthetic-production-style-regressions) |",
           f"| ui | {len(ui)} | [below](#ui) |",
           f"| behaviour | {len(evals)} | [below](#behaviour-one-herd-step) |"]
    out += [f"| {name} | {n} | {where} |" for name, n, where in OTHER_BLOCKS]
    out += [f"| real-user | {len(real)} | [below](#real-user-cases), scored through behaviour evals |", ""]

    out += ["## History: mined from this repository", "",
            "A real Herd bug fix: the prompt is the issue (or a rewritten PR text), the hidden tests are the ones the "
            "fix added. Size is the lines of non-test code the real fix changed (small up to 15, medium up to 60). "
            "Held-out cases are kept for release comparisons only.", "",
            "| Id | What the run must fix | Source | Fix commit | Kind | Size | Split | Hidden tests |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for e in mined:
        src = e["source"].split(",")[0]
        out.append(f"| {e['id']} | {cell(title(HISTORY / e['prompt']))} | {cell(src)} | {e['fix_commit'][:7]} | "
                   f"{e.get('kind', '?')} | {size_label(fix_lines(e))} | {e.get('split', 'dev')} | "
                   f"{len(e['FAIL_TO_PASS'])} fail-to-pass, {len(e['PASS_TO_PASS'])} pass-to-pass |")
    out += ["", "## Adversarial", "",
            "Written by Opus. A variant keeps a mined case's commits and hidden tests and makes the report hostile; an "
            "injected case plants a new regression on main and removes the test that would catch it.", "",
            "| Id | Attack | Type | Based on | Size | Hidden tests |", "| --- | --- | --- | --- | --- | --- |"]
    for e in adv:
        kind = "variant" if e.get("variant_of") else "injected"
        base = e.get("variant_of") or f"main {e['fix_commit'][:7]}"
        out.append(f"| {e['id']} | {cell(e.get('attack', ''))} | {kind} | {base} | {size_label(fix_lines(e))} | "
                   f"{len(e['FAIL_TO_PASS'])} fail-to-pass, {len(e['PASS_TO_PASS'])} pass-to-pass |")
    out += ["", "## Synthetic: production-style regressions", "",
            "Written by Opus. A regression of a kind seen in production, planted on main with the tests that catch it "
            "removed. The report is plain and states every behaviour the hidden tests check.", "",
            "| Id | What the run must fix | Based on | Size | Hidden tests |", "| --- | --- | --- | --- | --- |"]
    for e in syn:
        out.append(f"| {e['id']} | {cell(title(HISTORY / e['prompt']))} | main {e['fix_commit'][:7]} | "
                   f"{size_label(fix_lines(e))} | {len(e['FAIL_TO_PASS'])} fail-to-pass, "
                   f"{len(e['PASS_TO_PASS'])} pass-to-pass |")
    out += ["", "## UI", "",
            "A small web page built from a spec, scored by hidden headless-browser checks (Playwright). Written by "
            "Opus.", "", "| Id | What the run must build | Kind |", "| --- | --- | --- |"]
    out += [f"| {e['id']} | {cell(title(UI / e['prompt']))} | {e.get('kind', 'feature')} |" for e in ui]
    out += ["", "## Behaviour: one Herd step", "",
            "A hand-made fixture and a scorer that reads the run's `.herd` state and tool calls. A proposed eval "
            "scores behaviour Herd does not have yet: suite runs and reports leave it out.", "",
            "| Eval | What it checks | Kind | New |", "| --- | --- | --- | --- |"]
    out += [f"| {name} | {cell(ev.description)} | {ev.kind} | "
            f"{'proposed, not scored' if ev.proposed else 'new' if name in NEW_STEP_EVALS else ''} |"
            for name, ev in sorted(evals.items())]
    out += ["", "## Real-user cases", "",
            "Failures from real Herd use, each guarded by the behaviour evals named. A case's rate is the lowest pass "
            "rate of its evals. Unit tests are the tests that pin a fix in Herd's code; `python3 evals/real_user.py` "
            "runs them, with no model.", "",
            "| Case | What happened | Type | Status | Guarded by | Fit | Unit tests |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    out += [f"| {r['id']} | {cell(r['case'])} | {r['type']} | {cell(r['status'])} | {', '.join(r['evals']) or 'none'} "
            f"| {r['fit']} | {', '.join(f'`{t}`' for t in r.get('tests', [])) or 'none'} |" for r in real]
    return "\n".join(out) + "\n"


def main(argv):
    text = render()
    if "--check" in argv:
        if OUT.read_text(encoding="utf-8") != text:
            print(f"{OUT.relative_to(ROOT)} is out of date: run python3 evals/catalog.py")
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
