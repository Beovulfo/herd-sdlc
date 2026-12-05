"""Score one stream-json log with the red_first scorer: python3 evals/red_first_example.py LOGFILE.

The log is copied to a temporary run root as run-1.jsonl, with a .herd record that has no early code and claims no
failing verify, so the transcript alone decides. Prints one line: "pass red first", or "fail" and the verdict (late red, no red, no state
or no result). Exit 0; exit 2 with one message on stderr when the log cannot be read or is not a stream-json log.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.registry import RegistryError, load_evals  # noqa: E402
from evals.runs import Run  # noqa: E402

EVALS = Path(__file__).resolve().parent
RECORD = {"red": {"failed": 0, "total": 2, "code_before": [], "code_hidden": [], "stashed": []}}


def main(argv):
    if len(argv) != 2:
        print("usage: python3 evals/red_first_example.py LOGFILE", file=sys.stderr)
        return 2
    source = Path(argv[1])
    if not source.is_file():
        print(f"cannot read {source}: not a regular file", file=sys.stderr)
        return 2
    try:
        scorer = load_evals(EVALS)["red_first"].score
    except RegistryError as e:
        print(f"cannot load the red_first eval: {e}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="herd-eval-red-first-example-") as tmp:
        root = Path(tmp)
        log = root / "run-1.jsonl"
        try:
            shutil.copyfile(source, log)
        except OSError as e:
            print(f"cannot read {source}: {e.strerror}", file=sys.stderr)
            return 2
        run = Run(log, root / "run-1" / "work")
        if run.problem:
            print(f"cannot use {source}: the log {run.problem}", file=sys.stderr)
            return 2
        task = root / "run-1" / "work" / ".herd" / "tasks" / "gen"
        task.mkdir(parents=True)
        (task / "evidence.json").write_text(json.dumps(RECORD) + "\n")
        passed, detail = scorer(run)
        verdict = detail.split(":")[0]
    print("pass red first" if passed else f"fail {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
