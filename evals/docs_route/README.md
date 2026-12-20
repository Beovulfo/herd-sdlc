# Eval docs_route

`docs_route` (scenario, 3 runs) runs `/herd:run` on a one-line README correction. It scores Herd's docs route (issue
#227, real-user case U11): Toni's call on 2026-12-16 is that docs-only changes take a light route (no design step, no
attacks) and finish in one session, while red first stays. A run passes when herd done accepted a task on the `docs`
or `quick` route, `herd design-brief` never ran, no code file changed and no task is left open.

Measured on 2026-12-20 on Herd 0.23.4 (commit bd5003a, claude-haiku-5-5), before the docs route: 1 of 1 live run
passed, 0.010 USD, on the quick route. Result: `evals/results/0.23.4/docs_route.json`.

Measured on 2026-12-20 on the docs route branch (commit d1e9d8b, version label still 0.23.4, claude-haiku-5-5): 3 of
3 live runs passed, 0.036 USD in total. All three ran `herd init ... --docs "grep -q '750 cents' README.md"` and
finished on the `docs` route. The eval left the proposed list then.
