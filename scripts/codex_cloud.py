#!/usr/bin/env python3
"""Launch Codex Cloud from the supervisor host and retain its event stream for verification."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def launch(prompt, directory, environment=None):
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    command = ["codex", "exec", "--cloud", "--json"]
    if environment:
        command.extend(["--env", environment])
    command.extend(["--", prompt])
    report = {"thread_id": None, "status": "incomplete", "tokens": None}
    try:
        with (directory / "events.jsonl").open("xb") as events:
            with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as child:
                for line in child.stdout:
                    events.write(line)
                    events.flush()
                    event = json.loads(line)
                    if event.get("type") == "thread.started":
                        report["thread_id"] = event["thread_id"]
                    elif event.get("type") == "turn.completed":
                        usage = event.get("usage") or {}
                        counts = [usage.get(key) for key in ("input_tokens", "output_tokens")]
                        if all(type(count) is int and count >= 0 for count in counts) and sum(counts):
                            report["tokens"] = sum(counts)
                            report["usage"] = {key: usage[key] for key in ("input_tokens", "output_tokens")}
                        report["status"] = "turn_completed"
                code = child.wait()
                report["exit_code"] = code
                if code or not report["thread_id"]:
                    report["status"] = "incomplete"
                return code or int(report["status"] != "turn_completed")
    finally:
        (directory / "cloud-run.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, required=True, help="new directory for this launch")
    parser.add_argument("--env", help="saved Codex Cloud environment ID")
    parser.add_argument("prompt")
    args = parser.parse_args()
    sys.exit(launch(args.prompt, args.record, args.env))
