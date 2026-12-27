herd verify: refresh the PR description from the latest evidence

Part of #135

Part of #135 (field use on another project, Herd 0.14.2; still present on main at 0.14.7: the PR body is written only by `herd pr` and `herd done`, never after `herd verify`).

## Goal
After a task has a PR, every `herd verify` rewrites that PR's description from the latest evidence.json, so the PR never shows results that a later verify replaced.

## Field evidence
- After a session fixed a failing criterion and re-verified, its PR body still listed "C3 fails" and "Results were not re-run". In another PR, "Not proven" lines logged mid-build stayed after they were resolved. The session had to add a hand-written "Correction: the evidence below is out of date" note.
- Resolved notes: since 0.14.6, `herd note --fixed --closes N` closes an open note, so it leaves "Not proven"; but the PR body still only changes when `herd pr` or `herd done` runs again.

## Reproduction (synthetic)
`herd init t g --quick "test -f ok"`, `herd verify` (fails), a PR recorded in `.herd/tasks/t/pr`, `touch ok`, `herd verify` (passes): `gh pr edit` is never called, so the PR still says 0 of 1 proven.

## Success criteria
- A passing `herd verify` on a task with a recorded PR rewrites the PR body from the new evidence. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && mkdir bin && printf '#!/bin/sh\ncase "$1 $2" in "pr edit") cat > "%s/body.md";; "pr view") echo https://example.invalid/pr/1;; esac\nexit 0\n' "$d" > bin/gh && chmod +x bin/gh && python3 "$R/plugin/scripts/herd.py" init t g --quick "test -f ok" >/dev/null; python3 "$R/plugin/scripts/herd.py" verify >/dev/null; echo https://example.invalid/pr/1 > .herd/tasks/t/pr && touch ok && PATH="$d/bin:$PATH" python3 "$R/plugin/scripts/herd.py" verify >/dev/null && grep -q "1 of 1 criteria proven" body.md
- Without a recorded PR, or without `gh`, `herd verify` calls no `gh` and still exits as before. check: R=$PWD; d=$(mktemp -d); cd "$d" && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m i && mkdir bin && printf '#!/bin/sh\ntouch "%s/called"\nexit 0\n' "$d" > bin/gh && chmod +x bin/gh && python3 "$R/plugin/scripts/herd.py" init t g --quick true >/dev/null && PATH="$d/bin:$PATH" python3 "$R/plugin/scripts/herd.py" verify >/dev/null && test ! -f called

## When done
`herd verify` ends by refreshing the PR description (body only: no push, no title, draft or milestone change) when `.herd/tasks/<slug>/pr` exists and `gh` is on PATH. A failed `gh` call prints one warning line and never changes verify's exit code. The body says it describes the verified commit, plus uncommitted changes when the tree is dirty. Open notes closed with `--closes` leave "What is not proven" in the refreshed body.

## Exact output (added for the eval: the hidden tests check this wording)
- After a successful refresh, verify prints `pr: description refreshed`.
- The body lists an open note as `Open caveat: TEXT`; a closed one is left out.
- When the evidence has not changed, verify says it is `unchanged since` the last verify, and still refreshes.

## Behaviour the hidden tests check (added for the eval)

- `herd.py` has `refresh_pr(root, slug)`, called at the end of `herd verify`, and a module constant `PR_REFRESH_S`
  (seconds) used as the timeout of every `gh` call it makes.
- The calls, in order: `gh pr view URL --json body -q .body` (to read the current description) then `gh pr edit URL
  --body-file -`. Nothing is pushed. Each task edits the PR in its own record.
- The record `.herd/tasks/<slug>/pr` must hold exactly one `http://` or `https://` URL (surrounding spaces and line
  endings are fine, the URL is passed stripped). Anything else (empty, a number, `--title`, two URLs, extra words,
  `https://` alone, bytes that are not UTF-8, a folder) is not refreshed: one warning line on stderr containing `not
  refreshed`, and no `gh` call. With no `gh` on PATH verify is silent: nothing on stderr and no `pr:` line. A `gh` on PATH that fails, cannot start
  or hangs gives one warning line, and verify keeps its own exit code.
- The body's result line reads `**Result:** N of M criteria proven by a passing check (F failing, U unchecked)` with one
  table row starting `| C` per proven criterion, and it names the commit as ``on commit `SHA12`.`` or ``on commit
  `SHA12` plus uncommitted changes.``
- Herd's body ends with its footer line ``Opened by Herd with `herd pr`. Herd never merges: review the evidence
  above, then merge.`` Text after the last footer line in the current description (such as `Closes #1`) is kept after
  the new footer, byte for byte except that CRLF line ends become LF, and it does not grow on later refreshes. Without
  a footer line nothing is kept. When the current description cannot be read, the body is still refreshed and one
  warning containing `not kept` is printed. `herd pr` on an open PR keeps the tail the same way.
- `herd verify --only ID` writes no evidence and makes no `gh` call.
- `herd pr` that creates a new PR reads no description (no `gh pr view ... --json body`) and keeps no tail.
