"""Validate all three passes before comparing release results to the 0.24.19 baseline."""
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from evals import ce, suite  # noqa: E402

BLOCKS = ("swe-bench", "adversarial", "synthetic")
MODEL = "claude-haiku-5-5"


def validate(rows, block, version):
    expected = Counter((e["id"], p) for e in suite.entries(block) for p in (1, 2, 3))
    if Counter((r["instance"], r["rep"]) for r in rows) != expected:
        raise ValueError(f"{block} needs one record per case per pass")
    for r in rows:
        if r["herd"] != version or r["model"] != MODEL or not r["herd_arm"]:
            raise ValueError(f"wrong plugin or model for {r['instance']}")
        if not r["finished"] or r.get("ended") != "model" or r["usd"] is None:
            raise ValueError(f"incomplete run for {r['instance']} pass {r['rep']}")


def main(out, version):
    files = [out / f"suite-{b}-{MODEL}.jsonl" for b in BLOCKS]
    base = [HERE / "results" / "0.24.19" / f.name for f in files]
    for b, f in zip(BLOCKS, files):
        validate([json.loads(line) for line in f.read_text().splitlines()], b, version)
    verdict, report = ce.gate_text(files, base)
    (out / "report.md").write_text(report)
    return int(verdict != "ok")


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2]))
