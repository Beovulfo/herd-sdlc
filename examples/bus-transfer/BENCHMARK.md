# Benchmark: bus-transfer, first legs

The first published results of [`bus-transfer`](README.md): Herd and plain Claude Code on the same prompt, scored by the hidden verifier and probe in [`verifier/`](verifier).

## What was run

- Date: 2026-12-01. Claude Code 2.1.332.
- Arms, 10 runs each, 30 runs in all:
  - `haiku-herd`: Haiku builds, with Herd 0.18.1 (Sonnet designs).
  - `haiku-plain`: Haiku, no Herd.
  - `sonnet-plain`: Sonnet, no Herd.
- The same prompt, verbatim, in every run: [`prompt.md`](prompt.md).
- The verifier ran all sizes, S to XL, with 2 seeds per family and size: 48 cases per run. The probe sent 6 bad inputs per run.

## Results

Quality is the number of valid cases of 48. The interval is a 95 percent confidence interval of the mean. "Fully correct" counts runs with all 48 cases valid. Bad inputs handled counts the probe's 6 bad inputs over the 10 runs.

| Arm | Runs | Quality mean (of 48) | Quality sd | Quality 95% CI | Fully correct | Bad inputs handled | $ per run | Minutes per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| haiku-herd | 10 | 48.00 | 0.00 | [48.00, 48.00] | 10 of 10 | 60 of 60 | 0.539 ± 0.156 | 9.9 ± 2.1 |
| haiku-plain | 10 | 43.20 | 4.52 | [39.97, 46.43] | 2 of 10 | 54 of 60 | 0.391 ± 0.150 | 10.0 ± 3.2 |
| sonnet-plain | 10 | 47.10 | 2.85 | [45.06, 49.14] | 9 of 10 | 60 of 60 | 0.613 ± 0.113 | 5.0 ± 1.5 |

The table is the output of [`../suite/report.py`](../suite/report.py) on the three files in [`arms/`](arms). Check it with `python3 examples/bus-transfer/test_benchmark_numbers.py`.

## What is stored

- [`runs/`](runs): the code and tests of each of the 30 projects. No git history, no binaries.
- [`adapters/`](adapters): the adapter of each run.
- [`results/`](results): the verifier output (`NAME.txt`) and the probe output (`NAME.probe.txt`) of each run.
- [`arms/`](arms): one JSON file per arm, the input of `report.py`.

## Caveats

- Most failed cases in both plain arms are one behaviour. A query from a stop to itself is answered "not possible", and the verifier counts the zero-minute journey as correct.
- Most plain runs wrote Go. The probe only detects Python tracebacks, so the adapters report Go panics as crashes (issue #263).
- Several adapters were repaired for the local scoring setup. Only adapter faults were repaired, and only with what the adapter spec says.
- With 10 runs, Haiku with Herd and plain Sonnet differ by one run in ten (10 of 10 against 9 of 10 fully correct). That is not significant. Herd lifts Haiku above plain Haiku, and the data does not show it beats Sonnet.
- Cost per run is 38 percent higher with Herd than with plain Haiku (0.539 against 0.391 dollars). Time per run is about the same.
- The Sonnet plain arm has no Herd leg beside it, so this table says nothing about Herd with Sonnet.
- The SWE-bench style contamination concern does not apply: the task is new and the verifier is hidden and generated.
