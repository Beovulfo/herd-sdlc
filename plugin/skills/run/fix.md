# Fix route

For a bug fix or a refactor of existing code, where `herd triage` prints `route: fix`. Every step runs on Haiku.

1. Start with `herd init <slug> "<goal>" --request "<verbatim message>" --fix "<check>"`. The check is C1, the failing check: it must fail at the first verify (the bug, or the structure a refactor adds, such as an import that fails before the move).
2. Add C2 (agent-proposed): the tests of the module you change. They must pass at the first verify. Then go on with the standard route's steps: the second look, the six attacks, red.
3. Limit: 5 code files and 150 added lines since `herd init` (docs, tests and config do not count). `herd verify` warns when it is crossed, and `herd done` refuses.
4. Crossed: `herd cancel <slug>`, then `herd init <slug>-std "<goal>"` on the standard route, and `herd note --late-red "<why>"` for the code already written.
