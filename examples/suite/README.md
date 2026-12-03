# Suite report

`report.py` turns the scored runs of each arm (one task, one arm, several runs) into a Markdown
table. It is the reporting step of the suite that compares Herd with plain Claude models. Each table
row gives the mean, the sample standard deviation and a 95% t interval over the runs of one arm, so
a reader can see how much an arm's result moves between runs.

It is standard library only (Python 3.11 or newer) and refuses bad input instead of guessing:
a wrong row would look like a result.

## Input: one JSON file per task and arm

Each file holds one task and one arm with its runs. Key order, spacing and number spelling do not
matter. The file may start with a UTF-8 byte order mark.

```json
{
  "task": "route",
  "arm": "plain",
  "model": "model name as recorded",
  "herd": null,
  "claude_code": "2.0.0",
  "runs": [
    {"run": "r1", "quality": 40, "quality_max": 48, "fully_correct": false,
     "bad_inputs": 3, "bad_inputs_max": 6, "usd": 0.1, "minutes": 8},
    {"run": "r2", "quality": 44, "quality_max": 48, "fully_correct": false,
     "bad_inputs": 4, "bad_inputs_max": 6, "usd": 0.2, "minutes": 10},
    {"run": "r3", "quality": 48, "quality_max": 48, "fully_correct": true,
     "bad_inputs": 5, "bad_inputs_max": 6, "usd": 0.3, "minutes": 12}
  ]
}
```

Top-level fields:

- `task`: name of the task. Non-empty text, no control characters or line breaks.
- `arm`: name of the arm, such as `plain` or `herd`. Same rules as `task`.
- `model`: model name. Same rules as `task`. Checked, not shown in the table.
- `herd`: Herd version as text, or `null` for an arm without Herd. The key must be present.
- `claude_code`: Claude Code version as text. Same rules as `task`. Checked, not shown.
- `runs`: a list of 2 to 30 run objects.

Run fields (each run object):

- `run`: run id, non-empty text. Unique within the file.
- `quality`: score of the run, a number of 0 or more, at most `quality_max`.
- `quality_max`: the maximum quality, a number of 0 or more. Every run of one task, in every arm,
  must have the same value.
- `fully_correct`: `true` or `false`, taken as given.
- `bad_inputs`: whole number of 0 or more, at most `bad_inputs_max`.
- `bad_inputs_max`: whole number of 0 or more.
- `usd`: cost of the run in US dollars, a number of 0 or more.
- `minutes`: time of the run in minutes, a number of 0 or more.

Extra keys are ignored.

## Output

One block per task, tasks sorted by name. Inside a block, one row per input file, arms sorted by
name. In an arm cell, a `|` is written as `\|` and a `\` as `\\`.

```markdown
## route

| Arm | Runs | Quality mean (of 48) | Quality sd | Quality 95% CI | Fully correct | Bad inputs handled | $ per run | Minutes per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| plain | 3 | 44.00 | 4.00 | [34.06, 53.94] | 1 of 3 | 12 of 18 | 0.200 ± 0.100 | 10.0 ± 2.0 |
```

- `Runs`: number of runs in the file.
- `Quality mean`, `Quality sd`, `Quality 95% CI`: mean, sample standard deviation and the 95%
  t interval (mean plus or minus t times sd over the square root of the runs), two decimals.
  The t value is for n - 1 degrees of freedom. The interval is not clipped to the quality range.
- `Fully correct`: runs with `fully_correct` true, of all runs.
- `Bad inputs handled`: sum of `bad_inputs`, of the sum of `bad_inputs_max`.
- `$ per run` and `Minutes per run`: mean ± sample standard deviation.

## Command

```sh
python3 examples/suite/report.py runs/route-plain.json runs/route-herd.json > report.md
```

Add `--out FILE` to write the same bytes to a file instead of stdout.

## Refusals

If any file is refused, the command exits with status 2, prints one line on stderr naming the file
and the reason, prints nothing on stdout, and does not create or change the `--out` file. One bad
file refuses the whole command, because skipping it could change the table. Refused inputs include:
a missing, unreadable or empty file, a directory, bytes that are not UTF-8, invalid JSON, JSON nested
too deeply, a top level that is not an object, a repeated key, a missing field, a wrong type, NaN,
Infinity, numbers too large for a float, negative numbers, quality above `quality_max`,
`bad_inputs` above `bad_inputs_max`, fewer than 2 or more than 30 runs, a repeated run id, the same
task and arm in two files, a `quality_max` that differs within a task, values so large that the
interval is not finite, and an `--out` file that cannot be written (the old file is kept).

Known limits: arms over 30 runs are refused, so the t table stops at 29 degrees of freedom. The
interval assumes roughly normal quality. Values near the float limits are not tested. `--out`
naming an input file overwrites it.

## Tests

```sh
cd examples/suite && python3 -m unittest test_report test_attacks
```

`test_report.py` checks hand-solved numbers, grouping, each refusal and `--out`. `test_attacks.py`
holds the hostile checks: random inputs, scale and refusal rules. The CI workflow does not run
these tests yet.

## M6 section

`report_m6.py` prints the M6 section of [`../SUITE.md`](../SUITE.md): Herd 0.19.0 against the recorded
0.18.1 rows, with the routes taken, the right-to-wrong runs, the quality bar (one-sided Fisher exact
test) and the cost bar in three weightings. Its data is `results/m6/`: `final.json`, the 66 score files
`scores/m6g-*.json`, `routes.json` and `baseline-small.json`. The 0.18.1 rows come from the committed arm
and hard-result files. `results/m6/control/` holds the re-run of 0.18.1 on Claude Code 2.1.335 (`control.json`,
the 12 score files `scores/m6c-*.json`, and `transcripts.json` with the Claude Code version of each row and the turns
of two runs); the Claude Code column and the "Control: same Claude Code" table come from it. The report refuses
when these files disagree (stored means and Welch t against the runs, the control scores against `final.json`), when
a version or a turn is malformed, and when a $ Welch |t| is 1.96 or more, because the attribution sentence would then
be unsupported. `python3 report_m6.py [DATA_DIR] [--out FILE]` prints the section, and
`python3 report_m6.py --cost FILE` prints the three cost-bar lines for a JSON object with a `runs` list of
`{name, tk, usd}`. It refuses the same way as `report.py`: exit 2, one line on stderr, nothing on stdout,
and `--out` untouched. `test_report_m6.py` holds the tests: the committed data, the section (every number
recomputed from the raw JSON with separate code, and SUITE.md must contain the script's output), and the
refusals on mutated copies. Run it with `cd examples/suite && python3 -m unittest test_report_m6`. CI does
not run it.
