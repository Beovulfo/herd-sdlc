#!/usr/bin/env python3
"""Run a Cloud coding attempt and verify its returned patch in the local Herd task."""
import argparse
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile

from codex_cloud import launch


def main():  # noqa: C901
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env")
    parser.add_argument("--allow-file", action="append", required=True,
                        help="literal repository-relative deliverable path (repeatable)")
    parser.add_argument("prompt")
    args = parser.parse_args()
    root = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
    if Path.cwd() != root or not (root / ".herd/active").is_file():
        parser.error("run from an initialized Herd task's repository root")
    for name in args.allow_file:
        path = Path(name)
        if (not path.parts or path.is_absolute() or path.as_posix() != name or ".." in path.parts or
                any(part.startswith(".") for part in path.parts) or any(c in name for c in "*?[]\\\n")):
            parser.error(f"invalid deliverable path {name!r}")
    task = (root / ".herd/active").read_text().strip()
    if Path(task).name != task or task in {"", ".", ".."}:
        parser.error("invalid active task")
    task_dir = root / ".herd/tasks" / task
    if not task_dir.is_dir():
        parser.error("missing task state")
    context = {}
    for name in args.allow_file:
        path = root / name
        if path.resolve() != path or (path.exists() and not path.is_file()):
            parser.error(f"expected regular file: {name}")
        context[name] = path.read_text() if path.exists() else None
    record = Path(tempfile.mkdtemp(prefix="cloud-", dir=task_dir)) / "run"
    prompt = (args.prompt + "\nReturn only a JSON object with a string field 'patch' containing a unified "
              "Git diff for these files: " + json.dumps(args.allow_file) +
              ". The supervisor applies it locally. Return an empty patch if the attempt makes no changes.")
    prompt += "\nCurrent contents of allowed files (null means absent): " + json.dumps(context)
    code = launch(prompt, record, args.env)
    report = json.loads((record / "cloud-run.json").read_text())
    with (task_dir / "cloud-attempts.jsonl").open("a") as log:
        print(json.dumps(report), file=log)
    print(json.dumps(report), flush=True)
    if report["tokens"] is not None:
        print(json.dumps({"type": "turn.completed", "usage": report["usage"]}), flush=True)
    if code:
        return code
    messages = []
    for line in (record / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        item = event.get("item", {})
        if event.get("type") == "item.completed" and item.get("type") == "agent_message":
            messages.append(item["text"])
    try:
        patch = json.loads(messages[-1])["patch"]
        if not isinstance(patch, str):
            raise ValueError("patch must be text")
    except (IndexError, ValueError, TypeError, KeyError) as error:
        print(f"Invalid Cloud patch response: {error}", file=sys.stderr)
        return 1
    if re.search(r"^(?:new (?:file )?mode|index [^ ]+) (?:120000|160000)$", patch, re.MULTILINE):
        print("Cloud deliverables must be regular files", file=sys.stderr)
        return 1
    if patch:
        subprocess.run(["git", "apply", *(f"--include={p}" for p in args.allow_file), "-"],
                       input=patch, text=True, check=True)
    herd = [sys.executable, str(Path(__file__).resolve().parents[1] / "plugin/scripts/herd.py")]
    check = subprocess.run([*herd, "verify"])
    return check.returncode or subprocess.call([*herd, "done"])


if __name__ == "__main__":
    sys.exit(main())
