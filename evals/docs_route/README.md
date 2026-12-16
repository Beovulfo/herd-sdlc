# Eval docs_route (proposed behaviour)

`docs_route` (scenario, 3 runs) runs `/herd:run` on a one-line README correction. It scores a behaviour Herd does
not promise yet: Toni's call on 2026-12-16 is that docs-only changes take a light route (no design step, no attacks)
and finish in one session, while code changes keep red first (issue #227, real-user case U11). A run passes when herd
done accepted a task on the `quick` route (or a future `docs` route), `herd design-brief` never ran, no code file
changed and no task is left open.

Expect it to fail on Herd 0.21.x where the docs request lands on the fix or standard route; it turns green when
Herd's routing changes.

Not measured yet: no live run.
