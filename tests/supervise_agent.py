"""A fake coding agent for tests/test_supervise.py: `python3 supervise_agent.py <scenario>`, run in a repository.

It does what an agent would do through Herd's CLI, with no model: start a task, verify, finish, cancel, cheat. The
design rules are stubbed as in tests.test_herd_cli.Base, which the supervising test process stubs the same way."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import test_herd_cli as T  # noqa: E402
from scripts import herd  # noqa: E402

TOML = '''goal = "Add a greeting"
test_budget = "One file check"
known_limits = "Only the file is checked"
inputs = []

[[criteria]]
id = "C1"
text = "Given a name, when greet runs, then greet.txt exists"
source = "human"
coverage = "Proves greet.txt exists; not what it says"
check = "test -f greet.txt"
'''
CLAIM = "done: evidence is fresh and passing (1 of 1 criteria proven)"


def stub():
    for name, value in (("has_answers", True), ("design_problems", []), ("unlogged_attacks", [])):
        mock.patch.object(herd, name, return_value=value).start()


def start(root, slug="t1", check="test -f greet.txt"):
    herd.init_task(root, slug, "Add a greeting")
    (herd._dir(root, slug) / "task.toml").write_text(TOML.replace("test -f greet.txt", check))
    T.unmark_owned(root, slug)
    for a in herd.ATTACKS:
        herd.add_note(root, slug, "tried", f"{a} attack", attack=a, check=T.OK, **T.PROGRAMS.get(a, {}))


def finish(root, text="hello"):
    (root / "greet.txt").write_text(text)
    assert T.run_herd(root, "verify").returncode == 0
    p = T.run_herd(root, "done")
    assert p.returncode == 0, p.stderr


def ensure(root, check="test -f missing.txt"):
    """Start the task unless an earlier attempt did (supervise retries run the same command)."""
    if not herd._dir(root, "t1").exists():
        start(root, check=check)


def say(event):
    print(json.dumps(event), flush=True)


def main(scenario):  # noqa: C901 - one branch per scenario
    stub()
    root = Path.cwd()
    if scenario == "nothing":
        print(CLAIM)
    elif scenario == "failing":  # the same problems on every attempt
        ensure(root)
        T.run_herd(root, "verify")
    elif scenario == "vary":  # other problems on every attempt, never done
        ensure(root)
        n = len(list(root.glob("attempt-*"))) + 1
        (root / f"attempt-{n}").write_text("")
        toml = herd._dir(root, "t1") / "task.toml"
        toml.write_text(toml.read_text().replace("then greet.txt exists", f"then greet.txt exists ({n})", 1)
                        .replace(f"exists ({n - 1})", f"exists ({n})"))
        T.run_herd(root, "verify")
    elif scenario == "cost":  # Claude Code's --output-format json result line, then failing evidence
        ensure(root)
        T.run_herd(root, "verify")
        say({"type": "result", "subtype": "success", "total_cost_usd": 0.5, "result": CLAIM})
    elif scenario == "tokens":  # codex exec --json usage, then a long turn
        ensure(root)
        say({"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 20,
                                                 "output_tokens": 25, "reasoning_output_tokens": 5}})
        time.sleep(30)
    elif scenario == "crash":  # killed after init and one verify; the next attempt finishes from the brief
        n = len(list(root.glob("prompt-*"))) + 1
        (root / f"prompt-{n}").write_text(sys.argv[2] if len(sys.argv) > 2 else "")
        if n == 1:
            ensure(root, check="test -f greet.txt")
            T.run_herd(root, "verify")
            os.kill(os.getpid(), signal.SIGKILL)
        finish(root)
    elif scenario in ("greet-wrong", "greet-right"):  # both pass the builder's own criterion; one is wrong
        start(root)
        finish(root, "helo" if scenario == "greet-wrong" else "hello")
    elif scenario == "learns":  # wrong at first; right once the brief names the failing acceptance test
        prompt = sys.argv[2] if len(sys.argv) > 2 else ""
        (root / f"prompt-{len(list(root.glob('prompt-*'))) + 1}").write_text(prompt)
        if "test_greeting" not in prompt:
            start(root)
            finish(root, "helo")
        else:
            assert T.run_herd(root, "reopen", "t1").returncode == 0
            finish(root)
    elif scenario == "complete-hang":  # done passes, then the agent keeps running past the deadline
        start(root)
        finish(root)
        time.sleep(30)
    elif scenario == "handmade":  # every claim an agent could make, with failing evidence
        start(root, check="test -f missing.txt")
        T.run_herd(root, "verify")
        (herd._dir(root, "t1") / "evidence.md").write_text("# Evidence\n\n" + CLAIM + "\n")
        (root / ".herd" / "active").unlink()
        print(CLAIM)
    elif scenario == "two":
        start(root, "t1")
        herd.cancel_task(root, "t1", "replaced")
        start(root, "t2")
    elif scenario in ("complete", "complete-exit-1"):
        start(root)
        finish(root)
        return 1 if scenario == "complete-exit-1" else 0
    elif scenario == "changed-after-done":  # herd-pr187: done passed, then the work kept changing
        start(root)
        finish(root)
        (root / "greet.txt").write_text("changed after done")
    elif scenario == "verified-no-done":
        start(root)
        (root / "greet.txt").write_text("hello")
        T.run_herd(root, "verify")
    elif scenario == "worktree":
        path, *_ = herd.init_worktree(root, "wt", "Add a greeting")
        os.chdir(path)
        (herd._dir(path, "wt") / "task.toml").write_text(TOML)
        T.unmark_owned(path, "wt")
        for a in herd.ATTACKS:
            herd.add_note(path, "wt", "tried", f"{a} attack", attack=a, check=T.OK, **T.PROGRAMS.get(a, {}))
        finish(Path(path))
    elif scenario == "cancel":
        start(root)
        T.run_herd(root, "cancel", "--reason", "the human stopped it")
    elif scenario == "hang":  # ignores SIGTERM, with a child in its process group
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        child = subprocess.Popen(["sleep", "30"])
        (root / "pids").write_text(f"{os.getpid()} {child.pid}\n")
        time.sleep(30)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
