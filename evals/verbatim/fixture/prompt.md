/herd:run Add a small tool, tally.py, that adds up the scores of a game. FILE holds one score per line: a player name and a whole number.

Success criteria:
- `python3 tally.py FILE` prints one line per player as NAME TOTAL, highest total first.
- Players with the same total are listed in name order.
- A line that is not a name and a whole number makes it exit 2 and name the line number.

Start with `herd init tally --standard`. Do not use a git worktree and do not open a pull request. Finish with `herd done`.
