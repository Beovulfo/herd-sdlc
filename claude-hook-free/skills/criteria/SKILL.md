---
name: criteria
description: Write success criteria with runnable checks for a Herd task. Use when defining what "done" means for a goal, or when a Herd task has no criteria yet.
---

# Success criteria with checks

A task is done when its criteria pass, proven by commands. Criteria live in `.herd/tasks/<slug>/task.toml`. `herd` is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/herd.py"`.

On Codex, see [CLI invocation](../run/codex.md).

## Rules

1. **Outcomes, not steps.** "Given X, when Y, then Z", observable from outside. 3 to 6 criteria. Your own: one sentence, under 25 words.
   Output in steps, events, lines, records or state? Say what one unit is, and name each case that must produce it.
2. **Every criterion has a `check`:** a shell command (a test or a probe), exit 0 means pass. Under a minute each; slow ones set `timeout_s`. Each human criterion needs its own check.
3. **Human criteria are quoted, never changed.** Put the human's words in `text` exactly, with `source = "human"`; `herd done` refuses any other text. Never reword, drop or narrow them. Put your concrete scenario in a separate `agent-proposed` criterion. Each criterion the request lists needs one, or `herd done` refuses. The behaviour a request states in a list under a `Behaviour`, `Exact output` or `Requirements` heading needs a criterion too (agent-proposed is fine) whose text holds each sentence, and items need their own checks: `herd done` refuses a stated sentence no criterion quotes.
4. **Cover every word of a human criterion.** Testing one example is still narrowing. A criterion about what must keep working needs the case your change touches most: if the fix skips some branches, test a kept branch of that same kind. `any`, `every`, `all`, `whatever`, `many`, `each`, `arbitrary` need generated cases of different shapes, random ones included. `big`, `large`, `huge`, `thousands` need a scale check with a time limit. Covering only part? Say so in `test_budget`; add `agent-proposed` criteria for the rest. Add `coverage`: what its check proves and misses, about 30 words.
   Before requiring all N items to meet a threshold, check the real spread of values, not the average: a threshold valid items miss never passes.
5. **Fill gaps, never block.** Write missing checks yourself. If nothing can run, `check = ""`: unchecked, never met.
6. **Include one edge or failure case:** wrong input, empty state, or what must not change. Test each threshold in the request ("over $100") at, just below and just above it, as given and expected values ("$100 costs $100; $101 costs $90.90"). A failing check prints both ("expected 40, got 45"). List each input as a top-level `[[inputs]]` table (see Format): the program takes the human's form, never one the caller prepares first. Give each entry `readings = ["...", "..."]`, at least 2 ways a person could read the human's words for it. The first reading quotes the request, such as "the list of products (id:short name)": `herd check` refuses otherwise, and your `--example` runs on that form.
7. **Fail first.** `herd verify --red` before code exits 0 when every check fails; exit 1 names a check that already passes or ran zero tests, or says no criterion has one. Human criteria are then frozen. `herd done` refuses a check that ran zero or only skipped tests.
8. **Say what is not tested.** Top-level `test_budget`: what is and is not tested, at which level. `known_limits`: when the claim may fail.
9. **Validate.** `herd check` (run by every `herd verify`) warns about checks that run no project code (only `true`, `:`, `exit N`, `echo`, `printf`, `test -f/-e PATH`), vague `coverage`, limits that narrow an any/every claim and a missing `inputs`.

## Format

```toml
# Request: "Add a --json flag to the export command. The output must be valid JSON with every row."
goal = "Add a --json flag to the export command"
test_budget = "..."
known_limits = "..."

[[inputs]]   # top level; never inside [[criteria]]
human = "the rows to export"
program = "rows read from the database, as stored"
readings = ["every row", "only the rows on screen"]   # the first quotes the request

[[criteria]]
id = "C1"
text = "The output must be valid JSON with every row"   # the human's words
source = "human"
coverage = "Proves valid JSON and row count on 5 generated tables; not very large exports"
check = "python3 -m unittest tests.test_export_json"

[[criteria]]
id = "C2"
text = "Given no data, when `export --json` runs, then it prints [] and exits 0"
source = "agent-proposed"
check = "python3 -m unittest tests.test_export_empty"
```
