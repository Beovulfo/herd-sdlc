herd note: let a later note close an open one, so Not proven drops resolved limits

Part of #121 (field analysis of real Herd runs on a private research project, Herd 0.14.0; code cited at main 01097af).

## Goal
An `open` note can be closed by a later note, so the final report's "Not proven" line lists only what is still open when `herd done` runs.

## Field evidence (numbers only)
- 3 of 36 sessions had to warn the human in their final message that lines in Herd's pasted report were out of date ("Out-of-date lines below", "One stale line in the report below", a `found` note about a paraphrased request that was fixed 8 minutes later and still listed).
- In each, a limit written as `herd note --open` early in the run (a real run not done yet, a merge conflict expected) was resolved later in the same run, but `herd done` printed it under "Not proven".
- No cost in dollars; the cost is a human reading a report that contradicts the PR.

## Root cause
- `plugin/scripts/herd.py:1701` builds "Not proven" from every note of kind `open` ever written. Notes are append-only (`add_note`, `herd.py:1634`) and no note kind or flag closes an earlier one, so a resolved limit stays open for good.

## Reproduction (synthetic)
`herd init t g --quick true`, `herd note --open "real run not done yet"`, `herd verify`, `herd done`: "Not proven: real run not done yet." There is no way to say it is done; `herd note --fixed --closes 1 ...` is refused as an unknown flag.

## Success criteria
- `herd note --fixed --closes N "text"` closes open note N, and `herd done` no longer lists it under Not proven. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && python3 "$R/plugin/scripts/herd.py" init t g --quick true >/dev/null && python3 "$R/plugin/scripts/herd.py" note --open "real run not done yet" >/dev/null && python3 "$R/plugin/scripts/herd.py" note --fixed --closes 1 "real run done" >/dev/null && python3 "$R/plugin/scripts/herd.py" verify >/dev/null && python3 "$R/plugin/scripts/herd.py" done | grep "^Not proven" | grep -vq "real run not done yet"
- `herd note --open` prints the note's number so the agent can close it. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && python3 "$R/plugin/scripts/herd.py" init t g --quick true >/dev/null && python3 "$R/plugin/scripts/herd.py" note --open "x" | grep -q "#1"

## When done
Open notes are numbered in `herd note` output and in `herd status`. A closed open note moves from "Not proven" to "Caveats" as "opened at T, closed at T2". `--closes` on a note that is not open, or a number that does not exist, is refused with one line.

## Exact output (added for the eval: the hidden tests check this wording)
- `herd note --open` prints the note number as `#N`. `herd status` lists open notes as `- open #N: TEXT`, a closed one as `open #N (closed at T): TEXT`, and a count such as `1 open, 1 closed`.
- The report's Caveats line counts notes: `Caveats during the run: 1 found, 1 fixed, 1 open`, then one line per note with the time since the start, such as `- 1m 40s found: TEXT`, and open notes as `open #N: TEXT`; a closed one reads `open #N opened at T, closed at T2: TEXT`.

## Behaviour the hidden tests check (added for the eval)

- `--closes` takes `N` or `#N`. Closing a note that is already closed is refused like any note that is not open.
- Open notes written before numbering existed (no number field) are numbered by their order among the open notes.
- When every open note is closed, the report's Not proven line says `nothing open`.
- `--closes` goes only with `--fixed`. It is refused with another kind, with no kind, given twice or with no value, and so is blank note text. A value other than `N` or `#N` with plain ASCII digits (`-1`, `1.5`, `abc`, `²`, `##1`, `1,2`) is refused. Each refusal exits non-zero with no traceback and writes nothing.
- When notes.jsonl holds a line that does not parse, `--closes` is refused and writes nothing.
