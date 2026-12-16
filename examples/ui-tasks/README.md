# ui-tasks: small UI builds scored in a real browser

Three static web pages to build from a written spec (plain HTML, CSS and JavaScript, no build step), to measure
whether Herd's builder handles UI work, on Haiku as on Sonnet. Each run starts from a skeleton in `skeletons/ID`; the
hidden checks in `verifier/ui_checks.cjs` open the run's `index.html` in headless Chromium and use it the way a user
does: fields by their label, buttons by their name, dialogs and alerts by their role, focus by the keyboard.

| id | what is built | checks |
| --- | --- | --- |
| `ui-signup-form` | a sign-up form with live validation and a welcome screen | 5 |
| `ui-sortable-table` | a product table with sortable headers, `aria-sort` and a search box | 5 |
| `ui-confirm-dialog` | a modal confirm dialog with focus trap, Escape and focus return | 4 |

A run is resolved when every check passes; the suite also reports the share of checks passed (`Target tests`).
`verifier/reference/ID` holds a reference solution: `python3 ui_verify.py --gold ID` passes every check, and the
skeleton passes none. Two mutants were tried while writing the checks (a case-sensitive sort, a dialog without the
focus trap); each failed exactly its check.

## Run and score

    HERD_BENCH_CACHE=/somewhere python3 prefetch.py
    python3 ../../evals/suite.py run --block ui --herd-tag HEAD --model claude-haiku-5-5 --runs 3
    python3 ui_verify.py RUN_WORK ID [--json]

Scoring needs `node` and the `playwright` package with Chromium (`npm install -g playwright`, then
`npx playwright install chromium`). This is a scoring dependency of this benchmark only; Herd and the runs need
neither. Runs do not get a browser: an agent that wants to see its page must find its own way, as a real Herd user's
agent would.

## Limits

Three tasks is a probe, not a benchmark: enough to see whether Haiku falls clearly behind Sonnet on UI work, not to
rank small differences. The checks cover behaviour and accessibility, not looks.
