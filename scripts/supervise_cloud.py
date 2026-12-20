#!/usr/bin/env python3
"""Supervise Codex Cloud patches using the active task and acceptance tests on this host."""
import argparse
from pathlib import Path
import os
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-file", action="append", required=True)
    parser.add_argument("--env")
    parser.add_argument("--attempts", type=int, default=1)
    parser.add_argument("--acceptance")
    parser.add_argument("--acceptance-cmd")
    parser.add_argument("--max-tokens", type=int, help="requires verified Cloud usage reporting")
    parser.add_argument("prompt")
    args = parser.parse_args()
    if args.max_tokens is not None:
        parser.error("this Cloud transport reports zero usage on real turns; cannot enforce a token limit")
    if args.attempts < 1:
        parser.error("--attempts must be positive")
    scripts = Path(__file__).resolve().parent
    herd = scripts.parent / "plugin/scripts/herd.py"
    command = [sys.executable, str(herd), "supervise", "--attempts", str(args.attempts)]
    if (args.acceptance is None) != (args.acceptance_cmd is None):
        parser.error("--acceptance and --acceptance-cmd must be supplied together")
    if args.acceptance:
        command.extend(["--acceptance", args.acceptance, "--acceptance-cmd", args.acceptance_cmd])
    command.extend(["--prompt", args.prompt, "--", sys.executable, str(scripts / "cloud_patch_attempt.py")])
    if args.env:
        command.extend(["--env", args.env])
    for name in args.allow_file:
        command.extend(["--allow-file", name])
    command.extend(["--", "{prompt}"])
    os.execv(sys.executable, command)


if __name__ == "__main__":
    main()
