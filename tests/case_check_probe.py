"""Drive issue #219 through the herd command line on a throwaway task.

`<file>`: one step per line: `red` (herd verify --red), `ok`, `no <point>` (a contradiction on the case), `edit`
(change the case). Prints `refused`, `ran` or `noted` per step, then each second-look limit in the evidence.
`refuse <how>`: record a note Herd must refuse; exits with herd's code.
"""
import json
import sys
import tempfile
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import OK, PROGRAMS, committed_repo, run_herd

CASE = "sum"
TASK = ('goal = "g"\ntest_budget = "t"\nknown_limits = "k"\ninputs = []\nnarrowings = []\n\n[[criteria]]\n'
        'id = "C1"\ntext = "t"\nsource = "agent-proposed"\ncheck = "python3 -c \'raise SystemExit(1)\'"\n')
REFUSED = {"bad-verdict": ["--verdict", "maybe"],
           "collision": ["--verdict", "consistent", "--case", CASE],
           "one-bad": ["--verdict", "contradiction", "--case", f"{CASE},nope"]}


def setup(root):
    committed_repo(root)
    herd.init_task(root, "t1", "g", request="Add the numbers.")
    d = Path(root) / ".herd/tasks/t1"
    (d / "task.toml").write_text(TASK)
    (d / "ANSWERS.md").write_text("a")
    (d / "owned/cases").mkdir(parents=True)
    (d / "owned/cases" / f"{CASE}.in").write_text("1 2\n")
    (d / "owned/cases" / f"{CASE}.out").write_text("3\n")
    for a in herd.ATTACKS:
        herd.add_note(root, "t1", "tried", a, attack=a, check=OK, **PROGRAMS.get(a, {}))
    return d


def note(root, *args, text="seen"):
    return run_herd(root, "note", "--case-check", *args, text)


def steps(root, d, lines):
    out = []
    for line in lines:
        word, _, point = line.strip().partition(" ")
        if word == "red":
            run_herd(root, "verify", "--red")
            out.append("ran" if (d / "red.json").exists() else "refused")
        elif word == "edit":
            with open(d / "owned/cases" / f"{CASE}.out", "a") as f:
                f.write("x\n")
        elif word in ("ok", "no"):
            args = ["--verdict", "consistent"] if word == "ok" else ["--verdict", "contradiction", "--case", CASE]
            p = note(root, *args, text=point or "seen")
            out.append("noted" if p.returncode == 0 else p.stderr.strip())
    ev = d / "evidence.json"
    limits = json.loads(ev.read_text())["assumptions"] if ev.exists() else []
    return out + [f"limit: {x}" for x in limits]


def main(argv):
    with tempfile.TemporaryDirectory() as root:
        d = setup(root)
        if argv[0] == "refuse":
            p = note(root, *REFUSED[argv[1]])
            sys.stderr.write(p.stderr)
            return p.returncode
        print("\n".join(steps(root, d, [x for x in Path(argv[0]).read_text().splitlines() if x.strip()])))
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
