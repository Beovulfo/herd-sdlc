#!/usr/bin/env python3
"""Draft one herd-history instance from a mined candidate: its instances.json entry and its prompt file.

  python3 make_instance.py CANDIDATES.jsonl COMMIT ID [--issue N | --pr N] [--kind bug|feature] [--split dev|heldout]

The prompt is the GitHub issue's title and body as written (SWE-bench style), or the pull request's when there is no
issue, fetched with `gh api`. Two edits only, both mechanical: a trailing "Generated with" footer is dropped, and the
words in REDACT are replaced (the private project's name becomes "a private research project", people's names go). Read the draft before you keep it: the prompt must state the
problem the hidden tests check, and say nothing a reader could not know before the fix.

FAIL_TO_PASS leaves out tests that check documentation text (class or name with Docs, Readme, Skill or Spike): a
fix is not judged on prose. They stay in neither list. The entry is printed as JSON; the prompt is written to
prompts/ID.md unless it exists.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "Beovulfo/herd-sdlc"
# (pattern, replacement): the private project's name and words, and people's names, in issues that came from it
REDACT = ((re.compile(r"(The |the )?(Beovulfo/)?poi[_-]entry[_-]point( task| PR)?", re.I), "a private research project\\3"),
          (re.compile(r"Poito review", re.I), "review"), (re.compile(r"frontage", re.I), "example"),
          (re.compile(r"\bToni\b"), "The maintainer"))
FOOTER = re.compile(r"\n+\U0001f916 Generated with \[Claude Code\][^\n]*\s*$")
PROSE = re.compile(r"docs|readme|skill|spike", re.I)


def gh(path):
    return json.loads(subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True).stdout)


def statement(kind, number):
    data = gh(f"repos/{REPO}/{'issues' if kind == 'issue' else 'pulls'}/{number}")
    body = FOOTER.sub("", (data.get("body") or "").replace("\r\n", "\n")).rstrip()
    text = f"{data['title']}\n\n{body}\n"
    for pattern, replacement in REDACT:
        text = pattern.sub(replacement, text)
    return text


def is_prose(test_id):
    return bool(PROSE.search(test_id.split("::", 1)[1].split(".", 2)[-1]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("candidates")
    ap.add_argument("commit")
    ap.add_argument("id")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--issue", type=int)
    src.add_argument("--pr", type=int)
    ap.add_argument("--kind", choices=("bug", "feature"), default="bug")
    ap.add_argument("--split", choices=("dev", "heldout"), default="dev")
    ns = ap.parse_args(argv)
    rec = next((r for r in map(json.loads, Path(ns.candidates).read_text().splitlines())
                if r["commit"].startswith(ns.commit)), None)
    if rec is None or "dropped" in rec:
        print(f"{ns.commit} is not a kept candidate in {ns.candidates}", file=sys.stderr)
        return 2
    f2p = [t for t in rec["FAIL_TO_PASS"] if not is_prose(t)]
    p2p = [t for t in rec["PASS_TO_PASS"] if not is_prose(t)]
    if not f2p:
        print(f"{ns.commit}: every fail-to-pass test checks documentation text", file=sys.stderr)
        return 2
    prompt = HERE / "prompts" / f"{ns.id}.md"
    if not prompt.exists():
        prompt.parent.mkdir(exist_ok=True)
        prompt.write_text(statement("issue" if ns.issue else "pr", ns.issue or ns.pr), encoding="utf-8")
    entry = {"id": ns.id, "track": "mined", "kind": ns.kind, "split": ns.split, "repo": f"https://github.com/{REPO}.git",
             "base_commit": rec["parent"], "fix_commit": rec["commit"], "subject": rec["subject"],
             "source": f"{'issue' if ns.issue else 'pull'} #{ns.issue or ns.pr}", "prompt": f"prompts/{ns.id}.md",
             "test_files": rec["test_files"], "modules": rec["modules"], "FAIL_TO_PASS": f2p, "PASS_TO_PASS": p2p}
    print(json.dumps(entry))
    return 0


if __name__ == "__main__":
    sys.exit(main())
