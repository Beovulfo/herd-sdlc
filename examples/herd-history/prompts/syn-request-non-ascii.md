Accents, emoji and curly quotes vanish from the recorded request

## What happened
A teammate in Lyon ran `/herd:run Corrige l'étiquette « Prix réduit » 🎉`. The task's `request.md` reads
`Corrige l'tiquette  Prix rduit  ` and `herd check` then refused criteria that quote the request correctly, because
the quotes no longer match. Plain ASCII requests are fine.

## Repro
A session log (JSON lines, as Claude Code writes them, UTF-8) whose user message is the `/herd:run` command with
`<command-args>Add hello.sh that prints “hi”</command-args>`. The pre-init hook sees the session, then
`herd init t g`: `request.md` holds `Add hello.sh that prints hi`.

## Expected
- `log_request(path)` in `herd.py` returns the `<command-args>` text of the latest `/herd:run` message exactly as
  written, character for character: accented letters, emoji, typographic quotes, backslashes, `&amp;`, tabs and line
  breaks are all kept. This holds whether the message content is a string or a list of blocks with a `text` block.
- `herd init` writes that same text to `.herd/tasks/<slug>/request.md`, also when `herd init` cannot read the log
  itself and uses the message the pre-init hook read (the Bash sandbox can hide the log from `herd init`).
