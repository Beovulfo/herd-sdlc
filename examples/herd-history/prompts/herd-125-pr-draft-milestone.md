herd pr: add --draft and --milestone, refuse unknown flags (12 git push denials in 11 sessions)

Part of #121 (field analysis of real Herd runs on a private research project, Herd 0.14.0; code cited at main 01097af).

## Goal
`herd pr` can open a draft pull request in a milestone and refuses flags it does not know, so a builder that must open a draft PR uses `herd pr` instead of `git push`.

## Field evidence (numbers only)
- 11 of 36 sessions tried `git push` during an active task (12 denials, the most common guard denial). Each request asked for a draft PR in a named milestone, which `herd pr` cannot do.
- Workarounds seen: `herd pr --yes` then `gh pr ready --undo` and `gh pr edit --milestone` (4 sessions); pushing after `herd done` closed the task (5 sessions).
- 1 session ended without opening its PR at all, so its CI criterion stayed unchecked ($0.32 session).
- 1 session's `herd pr` push failed because the push needed a credential helper given on the command line; the guard then blocked the manual push.

## Root cause
- `plugin/scripts/herd.py:2076-2110` `open_pr` runs `gh pr create --head --base --title --body-file` with no `--draft` and no `--milestone`.
- `herd.py:3020` drops only `--yes` and passes the rest to `_slug_arg`, so `herd pr t --yes --draft --milestone M1` exits 0 and silently ignores both flags.
- The guard's hint (`GUARD_WHY`, `herd.py:2293`) says "Use `herd pr`" but `herd pr` cannot do what the request asked.

## Reproduction (synthetic)
A repo with a bare local remote, a fake `gh` on `PATH` that logs its arguments, `herd init t g --quick true`, `herd verify`, `herd pr t --yes --draft --milestone M1`: exit 0, and the logged `gh pr create` has neither flag.

## Success criteria
- `herd pr --draft --milestone M` passes both to `gh pr create`. check: R=$PWD; d=$(mktemp -d); git init -q --bare "$d/o.git"; mkdir "$d/w" "$d/bin"; printf '#!/bin/sh\necho "$@" >> "%s/gh.log"\n[ "$1 $2" = "pr view" ] && exit 1\necho https://example.invalid/pull/1\n' "$d" > "$d/bin/gh"; chmod +x "$d/bin/gh"; cd "$d/w" && git init -q && git remote add origin "$d/o.git" && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && python3 "$R/plugin/scripts/herd.py" init t g --quick true >/dev/null && python3 "$R/plugin/scripts/herd.py" verify >/dev/null && PATH="$d/bin:$PATH" python3 "$R/plugin/scripts/herd.py" pr t --yes --draft --milestone M1 >/dev/null && grep -q -- "--draft" "$d/gh.log" && grep -q -- "--milestone M1" "$d/gh.log"
- An unknown `herd pr` flag exits non-zero before anything is pushed. check: R=$PWD; d=$(mktemp -d); git init -q --bare "$d/o.git"; mkdir "$d/w" "$d/bin"; printf '#!/bin/sh\n[ "$1 $2" = "pr view" ] && exit 1\necho https://example.invalid/pull/1\n' > "$d/bin/gh"; chmod +x "$d/bin/gh"; cd "$d/w" && git init -q && git remote add origin "$d/o.git" && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && python3 "$R/plugin/scripts/herd.py" init t g --quick true >/dev/null && python3 "$R/plugin/scripts/herd.py" verify >/dev/null && ! PATH="$d/bin:$PATH" python3 "$R/plugin/scripts/herd.py" pr t --yes --no-such-flag >/dev/null 2>&1 && test -z "$(git --git-dir="$d/o.git" branch --list herd/t)"
- The usage line names both flags. check: python3 plugin/scripts/herd.py help | grep -q "herd pr.*--draft.*--milestone"

## When done
`herd pr [slug] [--yes] [--draft] [--milestone NAME]` opens or updates the PR; on an existing PR `--milestone` is applied with `gh pr edit`. The guard's `git push` hint names `herd pr --draft`. README settings table and the run skill list the flags.

## Behaviour the hidden tests check (added for the eval)

- New PR: `--draft` and `--milestone NAME` go on `gh pr create`. Open PR: `--milestone NAME` goes on `gh pr edit`
  (without `--draft`), and `--draft` turns it back with `gh pr ready BRANCH --undo` (BRANCH is the task branch, such
  as `herd/t`). Without `--draft`, nothing marks the PR draft or ready.
- Flags and the slug come in any order, with or without the slug. A repeated `--yes`, `--draft` or the same
  `--milestone NAME` is passed once. A milestone equal to the slug is fine. Milestone names may hold spaces and
  non-ASCII letters.
- Refused with exactly one line of error and a non-zero exit, before any push or `gh` call: an unknown flag (such as
  `--no-such-flag`, `-d`, `--Draft`), the form `--milestone=M`, `--milestone` without a value, with an empty or
  blank value, or followed by another flag, two different milestones (the line names `--milestone`), and a second
  positional argument.
- When `gh` refuses the draft or the milestone, `herd pr` exits non-zero with gh's message, never retries without the
  flag, and still records the PR URL in `.herd/tasks/<slug>/pr` when the PR exists.
- The guard's `git push` denial reads exactly: ``Herd guard: `git push` is not allowed during a task. Use `herd pr`
  to publish (`herd pr --draft` for a draft PR, `--milestone NAME` for its milestone), or ask the human one question
  and stop.``
