Most AI plugins and skills ask you to take their value on trust. Few publish a benchmark, and those that do often show too few runs to mean much. I am building Herd, a Claude Code plugin, data first: every claim comes from stored runs that anyone can rescore.

Of 12 popular agent workflow repositories I checked on 2026-12-02, 1 published a with and without result. The check was a README and file-name search, so it can miss things.

Here is what the Herd suite shows so far. On two tasks that build a new program from a prompt, Herd with a Haiku builder passed every case in all 20 runs. Plain Haiku was fully correct in 2 of 10 runs on one task and 2 of 7 on the other. Plain Sonnet was fully correct in 9 of 10 and 2 of 4. Herd costs about as much as plain Sonnet ($0.51 to $0.54 against $0.57 to $0.61) and more than plain Haiku.

Where Herd needs improvement: it is no better than plain on small bug fixes and refactors, and it costs about 20 times more there. Harder bug fixes are not measured yet. The plain arms have only 7 and 4 runs on one task, so those intervals are wide.

The benchmarks are public and rerunnable. Start with examples/SUITE.md in the Herd repository: it links every run and its score. The image shows each use case with its strengths and what still needs work.
