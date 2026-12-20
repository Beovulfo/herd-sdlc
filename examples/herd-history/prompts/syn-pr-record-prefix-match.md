herd verify passes extra words from the PR record to gh

## What happened
A task's `.herd/tasks/<slug>/pr` file was edited by a merge tool and ended up as
`https://github.com/acme/app/pull/12 --title wip`. The next `herd verify` ran `gh pr edit` with those extra words as
arguments, and the pull request was retitled "wip". Another record that held two URLs, one per line, edited the
wrong pull request. The check on the record only looks at how the text starts.

## Repro
A task with a recorded PR whose `pr` file holds `https://example.invalid/pull/1 extra`, `gh` on PATH: `herd verify`
calls `gh pr view` and `gh pr edit` with the bad record instead of refusing it.

## Expected
- `herd verify` refreshes the PR description only when the record holds exactly one `http://` or `https://` URL and
  nothing else. Surrounding spaces and line endings are fine, and the URL is passed to gh stripped.
- Anything else (empty, `7`, `--title`, `not a url`, `https://` alone, a URL followed by other words, two URLs on two
  lines, bytes that are not UTF-8) is not refreshed: verify prints exactly one line on stderr, containing `not
  refreshed`, makes no `gh` call at all, and keeps its own exit code.
