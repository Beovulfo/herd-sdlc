# Fix route

For a bug fix or a refactor of existing code: `herd init` printed `route: fix`. Every step runs on Haiku.

1. `herd init` already made the task. Write C1 in `.herd/tasks/<slug>/task.toml`: the failing check, a runnable command that must fail at the first verify (the bug, or the structure a refactor adds, such as an import that fails before the move).
2. Add at least one human criterion quoting the request's words for the wanted behaviour, each with its own check. The request lists success criteria or an `Expected` list? Add human criteria that quote every sentence of each item (a sentence that names cases gets its own criterion and check): `herd done` refuses a listed sentence no human criterion holds. Add C2 (agent-proposed): the tests of the module you change. They must pass at the first verify. Then go on with the standard route's steps: the second look, the six attacks, red. Here `herd verify --red` exits 1 naming C2 as already passing: that is expected, so do not tighten C2.
3. Limit: 5 code files and 150 added lines since `herd init` (docs, tests, config, images, binary files and data files under `docs/` do not count). `herd verify` warns when it is crossed, and `herd done` refuses.
4. Crossed, or the change is bigger than a fix: `herd reopen --standard <slug>`. It keeps the criteria, red, frozen and evidence files, lifts the limit and sets the route line of task.toml to standard. Then run `herd status` and follow its Design and Build lines, and `herd verify`.
