Reviews never count in headless sessions: builder tier unknown, rounds loop

Evidence (2026-11-24): every review note in .herd/tasks/speed (#32) and 3 of 4 in .herd/tasks/focus-review-impl (#30) has tier opus, builder_tier null, round false, unread 'the main session log is not one Herd saw (only the pre-init hook and the Stop gate record sessions)'. start.json sessions is None for speed. Headless `claude -p "/herd:run ..."` sessions are not recorded at herd init, so no review counts and the builder reruns review rounds (0.13.0 build: 4 rounds, 3 did not count; #32: 3 rounds, none counted).

Fix to design: record the session that runs herd init (transcript path from the hook input or CLAUDE_CODE_SESSION_ID), or fall back to its model; test with a real headless session.
