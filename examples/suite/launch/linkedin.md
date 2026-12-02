Most AI plugins and skills ask you to take their value on trust. Few publish one, and those often show too few runs. I am building Herd, a Claude Code plugin, data first: every claim comes from stored runs that anyone can rescore.

Of 12 popular agent workflow repositories I checked on 2026-12-02, 1 published a with and without result. The check was a README and file-name search, so it can miss things.

On two tasks that build a new program from a prompt, Herd with a Haiku builder passed every case in all 20 runs. Plain Haiku was fully correct in 2 of 10 runs on one task and 2 of 7 on the other. Plain Sonnet was fully correct in 9 of 10 and 2 of 4. Herd costs about as much as plain Sonnet ($0.51 to $0.54 against $0.57 to $0.61) and more than plain Haiku.

Where Herd needs improvement: it is no better than plain on small bug fixes and refactors, and it costs about 20 times more there. On 7 harder bug fixes, Herd and plain Haiku both resolve 6.0 of 7 per run, and Herd costs about 18 times more. Plain Sonnet resolves the one both fail, in 3 of 3 runs, but its fix matches the upstream fix that the hidden test checks, so that may be memory, not skill. The plain arms have only 7 and 4 runs on the supermarket task, so those intervals are wide.

The benchmarks are public and rerunnable. Start with examples/SUITE.md: it links every run and its score.
