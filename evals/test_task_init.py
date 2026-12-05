"""The task_init scorer on every recorded run, read through evals.runs and evals.registry."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from evals.registry import load_evals
from evals.runs import Run

EVALS = Path(__file__).resolve().parent
RECORDED = EVALS / "task_init" / "recorded"
# case -> the verdict the scorer must give (the good run passes; each bad run fails for its own reason)
VERDICTS = {"good": True, "no_init": False, "init_failed": False, "no_state": False}


def scorer():
    return load_evals(EVALS)["task_init"].score


class TestTaskInitScorer(unittest.TestCase):
    def test_every_recorded_case_has_its_verdict(self):
        self.assertEqual(sorted(p.name for p in RECORDED.iterdir() if p.is_dir()), sorted(VERDICTS))
        for case, want in VERDICTS.items():
            with self.subTest(case=case):
                passed, detail = scorer()(Run(RECORDED / case / "run-1.jsonl", RECORDED / case / "run-1" / "work"))
                self.assertIs(passed, want, detail)
                self.assertTrue(detail)

    def test_wording_never_changes_the_verdict(self):
        tmp = Path(tempfile.mkdtemp(prefix="herd-eval-wording-"))
        try:
            for case, want in VERDICTS.items():
                src = RECORDED / case
                for words in ("I ran herd init and it succeeded.", "herd init failed, I stopped.", ""):
                    dst = tmp / case
                    shutil.rmtree(dst, ignore_errors=True)
                    shutil.copytree(src, dst)
                    log = dst / "run-1.jsonl"
                    events = [json.loads(x) for x in log.read_text().splitlines()]
                    for ev in events:
                        for block in (ev.get("message") or {}).get("content") or []:
                            if isinstance(block, dict) and block.get("type") == "text":
                                block["text"] = words
                    events.append({"type": "assistant", "message": {"content": [{"type": "text", "text": words}]}})
                    log.write_text("".join(json.dumps(x) + "\n" for x in events))
                    with self.subTest(case=case, words=words):
                        self.assertIs(scorer()(Run(log, dst / "run-1" / "work"))[0], want)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
