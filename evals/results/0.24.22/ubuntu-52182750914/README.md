# Acceptance review candidate on Ubuntu, 28 December 2026

[Original job](https://github.com/Beovulfo/herd-sdlc/actions/runs/52158069485) and [recovery job](https://github.com/Beovulfo/herd-sdlc/actions/runs/52182750914). The [release gate](report.md) passed. This is a candidate archive, outside baseline discovery.

Of 129 attempts, 127 resolved. All 113 accepted attempts passed hidden checks. Herd did not accept 14 resolved attempts. It also withheld acceptance on the two misses, pytest-7490 pass 2 and sympy-22456 pass 3. No test weakening was recorded. All 87 SWE-bench reports were complete.

The four previously false-accepted cases passed a separate pilot and all twelve full-gate attempts. The symlink case was accepted twice in the gate. A local control with a deliberately overstrict rule for .env.example reproduced the earlier 33/34 score, but the regression checker correctly refused that control. The original candidate diff was unavailable, so its specific cause remains unknown.

## Recovery and limitations

After 13 model errors and one cut-off, the runner reused all 115 completed attempts unchanged and replaced only the 14 incomplete attempts. The retry preflight initially encountered a provider rate limit. Both jobs used the same plugin and scoring code. A local comparison checked every retained record and a replay reproduced the report byte for byte. Temporary root paths are omitted here. The selected records total USD 17.13. Recorded case cost including the pilot and interrupted attempts was USD 20.05, excluding isolation probes and any unreported use.

The independent reviewer was observed on 79 of 129 attempts. The three clarified prompts also changed, so the results cannot isolate its effect. In pass 3, adv-184-noisy recorded a repository-local Herd invocation and adv-147-wrong-hint matched two lines from the newer implementation. The gate includes both. Investigate these signals before attributing improvements to the reviewer.
