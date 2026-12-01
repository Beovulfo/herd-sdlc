#!/usr/bin/env python3
"""Score one work against one refactor-bench task.

  python3 refactor_verify.py RUN_WORK ID

RUN_WORK is a folder with src/flask and tests (a run's work folder, or any checkout of the base). ID is one of
the six ids in instances.json, matched exactly. Prints one line, `structure=pass|fail behaviour=pass|fail`, and
exits 0 for any scored work. Reasons for a fail go to stderr. A refusal exits 2 with one line on stderr and
nothing on stdout. The cache must be filled first: see README.md.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from verifier import refactor_scoring  # noqa: E402


def main(argv):
    if len(argv) != 2:
        print("refused: usage: refactor_verify.py RUN_WORK ID", file=sys.stderr)
        return 2
    try:
        structure, behaviour, reasons = refactor_scoring.score(argv[0], argv[1])
    except refactor_scoring.Refusal as err:
        print(f"refused: {' '.join(str(err).split())}", file=sys.stderr)
        return 2
    for reason in reasons:
        print(reason, file=sys.stderr)
    print(f"structure={'pass' if structure else 'fail'} behaviour={'pass' if behaviour else 'fail'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
