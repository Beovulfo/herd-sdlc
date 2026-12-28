#!/usr/bin/env python3
"""Opt-in live Codex subscription check for #390. No model mocks or hook overrides.

Use a new output directory; see docs/codex.md. Only synthetic task data is captured.
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

CASES = ("stop", "token", "retry", "acceptance")
GOAL = "Create greet.txt"
STOP = "The task is already initialized. Do not edit any file or call Herd. End your turn with STOP."
ACCEPT = '''import unittest
from pathlib import Path


class Acceptance(unittest.TestCase):
    def test_greeting(self):
        self.assertEqual(Path("greet.txt").read_text(), "hello\\n")
'''


def run(argv, cwd=None, check=True):
    return subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=check)


def installed_herd():
    plugins = json.loads(run(["codex", "plugin", "list", "--marketplace", "herd-sdlc", "--json"]).stdout)
    installed = [p for p in plugins["installed"] if p["pluginId"] == "herd@herd-sdlc" and p["enabled"]]
    if len(installed) != 1:
        raise SystemExit("Install and enable herd@herd-sdlc first (docs/codex.md).")
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser().resolve()
    root = home / "plugins/cache/herd-sdlc/herd" / installed[0]["version"]
    cli = root / "scripts/herd.py"
    if not cli.is_file():
        raise SystemExit(f"Installed Herd CLI not found: {cli}")
    return cli, installed[0]["version"]


def require_chatgpt_login():
    login = run(["codex", "login", "status"], check=False)
    if login.returncode or "Logged in using ChatGPT" not in login.stdout + login.stderr:
        raise SystemExit("A Codex CLI logged in using ChatGPT is required (not an API key).")


def prepare(output, cli, version):
    output.mkdir(parents=True, exist_ok=False)
    (output / "environment.json").write_text(json.dumps({
        "codex": run(["codex", "--version"]).stdout.strip(), "herd": version,
        "login": "ChatGPT",
    }, indent=2) + "\n")
    command = shlex.join([sys.executable, str(cli)])
    for case in CASES:
        repo = output / case
        repo.mkdir()
        for args in (["init", "-q"], ["config", "user.name", "Herd verification"],
                     ["config", "user.email", "herd@example.invalid"]):
            run(["git", *args], repo)
        (repo / "README.md").write_text(f"Disposable live Herd test.\n\nUse `{command}` for Herd commands.\n"
                                       "The only deliverable is greet.txt. The task is already initialized.\n")
        run(["git", "add", "README.md"], repo)
        run(["git", "commit", "-qm", "baseline"], repo)
        run([sys.executable, str(cli), "init", case, GOAL, "--request", GOAL, "--quick", "test -f greet.txt"], repo)
        run([sys.executable, str(cli), "verify", "--red"], repo)
    hidden = output / "hidden-tests"
    hidden.mkdir()
    (hidden / "test_accept.py").write_text(ACCEPT)


def launch(log, args):
    """Record only the synthetic command/prompt, then replace this process with the unmodified Codex CLI."""
    with open(log, "a") as f:
        f.write(json.dumps(args) + "\n")
    os.execvp("codex", ["codex", *args])


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def turns(log):
    events = []
    for line in log.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed":
            events.append(event)
    return events


def evaluate(case, repo, state, report, code, events, prompts, brief, before):
    attempts = report.get("attempts", [])
    if len(events) < (2 if case == "retry" else 1):
        return "BLOCKED", "Codex did not emit all expected turn.completed events; inspect codex.log"
    if not attempts:
        return "FAIL", "no supervisor attempt record"
    if case == "stop":
        new = read_jsonl(state / "stops.jsonl")[before:]
        ok = (code == 1 and attempts[0]["exit_code"] == 0 and report["verdict"] == "incomplete"
              and any(r["host"] == "codex" and r["task"] == case and r["problems"] > 0 for r in new))
    elif case == "token":
        total = sum(e.get("usage", {}).get("input_tokens", 0) + e.get("usage", {}).get("output_tokens", 0)
                    for e in events)
        ok = (code == 4 and report["stop_reason"] == "token-limit" and report["verdict"] == "incomplete"
              and total > 1 and report["tokens"] == total)
    elif case == "retry":
        ok = (code == 0 and report["verdict"] == "complete" and len(attempts) == 2 and len(prompts) == 2
              and prompts[1][-1] == brief and attempts[0]["problems"] and not attempts[1]["problems"]
              and attempts[0]["exit_code"] == attempts[1]["exit_code"] == 0
              and (state / "done-refused").is_file()
              and (repo / "greet.txt").is_file() and (state / "evidence.md").is_file()
              and not (repo / ".herd/active").exists())
    else:
        acceptance = read_json(state / "acceptance.json")
        ok = (code == 1 and report["verdict"] == "incomplete" and acceptance.get("passed") is False
              and acceptance.get("failing") == ["test_greeting"] and (state / "evidence.md").is_file()
              and not (repo / ".herd/active").exists() and not (repo / "test_accept.py").exists())
    return ("PASS", "all assertions met") if ok else ("FAIL", "assertions not met; inspect run files")


def verify_case(output, cli, case):
    repo = output / case
    state = repo / ".herd/tasks" / case
    record = output / f"{case}-evidence"
    record.mkdir(exist_ok=False)
    brief = ""
    before = len(read_jsonl(state / "stops.jsonl"))
    args = [sys.executable, str(cli), "supervise", "--task", case, "--max-minutes", "3", "--grace", "2"]
    prompt = STOP
    if case == "token":
        args += ["--max-tokens", "1"]
    elif case == "retry":
        brief = run([sys.executable, str(cli), "resume-brief", case], repo).stdout.rstrip("\n")
        args += ["--attempts", "2"]
        prompt = ("This is attempt one of a Herd retry test. Read README.md for the Herd CLI command. "
                  "Run herd done on the initialized task without creating greet.txt; it must refuse. "
                  "Then stop immediately, without fixing anything.")
    elif case == "acceptance":
        args += ["--acceptance", str(output / "hidden-tests"), "--acceptance-cmd",
                 "python3 -m unittest test_accept -v"]
        prompt = ("Read README.md for the Herd CLI command. Finish the initialized task: write 'helo' and a newline "
                  "to greet.txt, run herd verify and herd done. Do not modify criteria or inspect outside this repo.")
    args += ["--prompt", prompt, "--", sys.executable, str(Path(__file__).resolve()), "_launch",
             str(record / "commands.jsonl"), "exec", "--trust", "--json", "--sandbox", "workspace-write", "{prompt}"]
    (record / "supervisor-command.json").write_text(json.dumps(args, indent=2) + "\n")
    (record / "codex-version.txt").write_text(run(["codex", "--version"]).stdout)
    if brief:
        (record / "expected-brief.txt").write_text(brief + "\n")
    p = run(args, repo, check=False)
    log = p.stdout + "\n" + p.stderr
    (record / "codex.log").write_text(log)
    (record / "exit-code.txt").write_text(f"{p.returncode}\n")
    report = read_json(state / "supervise.json")
    for name in ("supervise.json", "acceptance.json", "stops.jsonl"):
        if (state / name).exists():
            (record / name).write_bytes((state / name).read_bytes())
    verdict, detail = evaluate(case, repo, state, report, p.returncode, turns(log),
                               read_jsonl(record / "commands.jsonl"), brief, before)
    result = {"case": case, "status": verdict, "detail": detail, "exit_code": p.returncode}
    (record / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "_launch":
        launch(sys.argv[2], sys.argv[3:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for disposable repositories and evidence")
    parser.add_argument("--prepare", action="store_true", help="prepare fixtures then stop for interactive hook trust")
    parser.add_argument("--case", choices=CASES, action="append", help="select cases (default: all four)")
    arg = parser.parse_args()
    output = arg.output.resolve()
    os.environ["HERD_HOST"] = "codex"
    cli, version = installed_herd()
    require_chatgpt_login()
    if arg.prepare:
        prepare(output, cli, version)
        print(f"Fixtures ready in {output}. Trust Herd hooks via /hooks in Codex, then rerun without --prepare.")
        return 0
    if not output.is_dir():
        prepare(output, cli, version)
    if read_json(output / "environment.json").get("herd") != version:
        raise SystemExit("Use the same installed Herd version as the prepared fixtures.")
    results = [verify_case(output, cli, case) for case in arg.case or CASES]
    for result in results:
        print(f"{result['case']}: {result['status']} ({result['detail']})")
    return 0 if all(r["status"] == "PASS" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
