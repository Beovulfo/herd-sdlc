# Docs route

For a change to documentation only: Markdown, reStructuredText or AsciiDoc files, and images. No code, config, tests, agent instructions (`SKILL.md`, `CLAUDE.md`, `AGENTS.md`), dot-folders or files that `herd.toml` `[docs] code` lists.

1. Run `herd init <slug> "<goal>" --docs "<check>" --request "<their message, verbatim>"`. The check fails before your edit, such as `grep -q '<the new text>' README.md`. It refuses a `high` risk floor: then use the standard route.
2. Skip the design step, the second look and the six attacks: Herd does not ask for them. Add a criterion for each claim the request makes (a number, a link, a command), each with a check that fails first. Quote the request in human criteria when it lists success criteria.
3. Still required: red first (`herd verify --red` exits 0), the edit, `herd verify` passes, `herd done`, the final report. `herd done` refuses when no check failed at the first verify.
4. Every `herd verify` reads the changed paths. A changed or deleted file that is not documentation makes `herd done` refuse. The change needs code after all? Run `herd reopen --standard <slug>`, then `herd status`, and follow the standard route from the second look (run step 2).
