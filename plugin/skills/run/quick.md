# Quick route

For a trivial change: one file, no new behaviour surface, and an existing command that can fail first.

1. Run `herd init <slug> "<goal>" --quick "<check>" --request "<their message, verbatim>"`. On Codex, supply the verbatim request with `--request`. Claude Code uses the logged request when available. It refuses a `high` risk floor: then use the standard route.
2. Skip triage, criteria, the gate and break it: continue at run step 4 (red). The request lists success criteria or an `Expected` list? Then it is not trivial: use the standard route.
3. Still required: red first (`herd verify --red` exits 0), build, `herd verify` passes, `herd done`, the final report. `herd done` refuses when the check that passes did not fail at the first verify, or was changed after it. If the request was already met before any change, say why with `herd note --late-red "<why>"`.
