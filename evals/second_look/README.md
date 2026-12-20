# Eval second_look

`second_look` (scenario, 3 runs) runs `/herd:run` on a new command line tool in a repository with no code, so the task
is on the standard route. Step 2 of the run skill asks for the second look before any attack: `herd design-brief`,
answered in `.herd/tasks/<slug>/ANSWERS.md`. A run passes when a Bash call ran `herd design-brief` without an error
before the first `herd verify` call, and some task has a non-empty, regular ANSWERS.md. The prompt stops the run
after `herd verify --red`.

A design-brief run by the designer subagent counts: its tool calls are in the same stream. Real-user case: U14.

Measured on 2026-12-20 on Herd 0.23.4 (commit bd5003a, claude-haiku-5-5): 1 of 1 live run passed, 0.041 USD ("herd design-brief ran before any verify and task wordfreq has ANSWERS.md"). One run is a pilot that shows the fixture and scorer work, not a pass rate. Result: `evals/results/0.23.4/second_look.json`.
