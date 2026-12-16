Stop gate blocks a session that did run herd init, when init was called through a shell variable

Found in a benchmark leg on Herd 0.14.10. A subagent ran `H=.../herd.py && python3 "$H" init route-optimizer ...`,
and `herd done` passed. The Stop gate then blocked 3 stops in a row with "no Herd task was started", because it only
recognises a literal `herd.py init` in the session's commands; after shell splitting the word is `$H`.

## Expected

A task whose recorded session is this session counts as an init, however the `herd init` command was written. A task
started by another session does not count. Sessions that really never started a task are still blocked as before.
