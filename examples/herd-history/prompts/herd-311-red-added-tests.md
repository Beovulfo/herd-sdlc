herd done refuses when a test the task added fails

Found by the M7 replay (2026-12-04): run m6g-ref4-r03 (Herd 0.19.0) added its own test file, tests/test_send_from_directory_helper.py, whose test fails (it asserts a path that does not exist). Its criteria ran only tests/test_helpers.py, so `herd verify` and `herd done` passed while the repository's own suite was red, and the hidden verifier failed the run on behaviour.

## Goal
`herd done` refuses when a test file the task added or changed fails, so a run cannot finish with its own red test left in the repository.

## Success criteria
- `herd done` refuses a task whose diff adds a test file with a failing test, and names the file. check: `python3 -m unittest tests.test_added_tests`
- `herd done` passes when every added or changed test file passes, and runs only those files, not the whole suite. check: `python3 -m unittest tests.test_added_tests`
- Test files are found from the git diff against the task base and the repository's test layout (structure only, no word list). check: `python3 -m unittest tests.test_added_tests`

## When done
A run that leaves a red test it wrote cannot pass `herd done`; the refusal names the file and the failing test; the extra time is only the added test files.
