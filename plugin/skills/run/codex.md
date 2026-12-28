# Run Herd on Codex

On Codex, let `<plugin-root>` be the absolute directory two levels above this skill's directory.
Use `HERD_HOST=codex python3 "<plugin-root>/scripts/herd.py" <command>` for every Herd call,
substituting that path literally. Keep the tool's working directory set to the project or task worktree.

For the run skill, design and build in this session. Keep the second-look answers and every evidence step.
The run skill's Claude Code model routing does not apply. Run checks in the project or task worktree.

After red on a fix or standard task, use the `herd-reviewer` profile if installed and delegation is authorized.
Give the reviewer the request, project folder and task.toml path. Wait for the verdict before editing. Follow step 5
for every gap. Without that profile or permission, self-review and report independent review unavailable. A missing
or unverified receipt does not count as an independent review. Never write review.json or run the hook manually.

If Codex blocks a required Git write, use its normal approval flow for that operation.
If init warns that it could not create the branch, create the printed branch before building.
