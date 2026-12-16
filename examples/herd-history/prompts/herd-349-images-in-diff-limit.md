Fix-route diff limit counts images as code files

Found on a private research project PR #109 (Herd 0.19.3, 2026-12-05): re-rendering 30 proof images (docs/example/*.png) made the fix-route size check count 32 code files and refuse with "re-init on the standard route", though only 2 code files changed.

## Goal
The fix-route diff limit counts only code files: binary and image files (png, jpg, gif, svg, pdf) and data files under docs/ never count.

## Success criteria
- A fix task whose diff adds 30 png files and changes 2 code files is within the limit. check: `python3 -m unittest tests.test_fix_route`

## When done
Generated artefacts no longer push a small fix off the fix route; the CHANGELOG names the case.
