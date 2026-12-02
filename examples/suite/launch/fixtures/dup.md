# Benchmark suite

Herd (Haiku builds, Sonnet designs) against plain Haiku and plain Sonnet. Claude Code 2.1.332, Herd 0.18.1, 2026-12-01 to 2026-12-02.

Data: [`bus-transfer/arms`](bus-transfer/arms) and [`supermarket-route/suite/arms`](supermarket-route/suite/arms).

## bus-transfer (10 runs per arm)

| Arm | Runs | Quality mean (of 48) | Quality sd | Quality 95% CI | Fully correct | Bad inputs handled | $ per run | Minutes per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| haiku-herd | 10 | 48.00 | 0.00 | [48.00, 48.00] | 10 of 10 | 60 of 60 | 0.539 ± 0.156 | 9.9 ± 2.1 |
| haiku-herd | 10 | 48.00 | 0.00 | [48.00, 48.00] | 10 of 10 | 60 of 60 | 0.539 ± 0.156 | 9.9 ± 2.1 |
