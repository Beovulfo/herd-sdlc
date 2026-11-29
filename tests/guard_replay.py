"""Replay Agent calls through the guard on a throwaway task: `python3 -m tests.guard_replay FILE`.

FILE holds one JSON object per line, the Agent tool's input. Prints `allow` or `deny` per call, then the final
report's Caveats line."""
import json
import sys
import tempfile
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import committed_repo


def replay(root, calls):
    """The guard's decision for each Agent input, then the Caveats line of the final report."""
    out = ["deny" if herd.guard(root, {"cwd": str(root), "tool_name": "Agent", "tool_input": c}) else "allow"
           for c in calls]
    ev = {"task": "t1", "goal": "a task", "head": "0" * 40, "results": []}
    report = herd.final_report(root, "t1", ev, herd.load_notes(root, "t1"))
    return out + [line for line in report if line.startswith("Caveats:")]


def main(argv):
    try:
        calls = [json.loads(line) for line in Path(argv[0]).read_text().splitlines() if line.strip()]
        if not calls or not all(isinstance(c, dict) for c in calls):
            raise ValueError("each line is one JSON object")
    except (OSError, ValueError, IndexError) as e:
        print(f"guard_replay: {e}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        committed_repo(root)
        herd.init_task(root, "t1", "a task", request="a task")
        print("\n".join(replay(root, calls)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
