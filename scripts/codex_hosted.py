#!/usr/bin/env python3
"""Run one hosted Codex turn over App Server stdio inside a host-enforced sandbox."""
import argparse
import json
import os
import tempfile
from contextlib import ExitStack
import subprocess
import sys


def run(server, prompt):  # noqa: C901 - one branch per App Server message
    def send(message):
        server.stdin.write(json.dumps(message) + "\n")
        server.stdin.flush()

    def request(number, method, params):
        send({"id": number, "method": method, "params": params})
        for message in messages:
            if message.get("id") == number and "method" not in message:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message["result"]
            reject_request(message)
        raise RuntimeError(f"server disconnected during {method}")

    def reject_request(message):
        if "id" in message and "method" in message:
            send({"id": message["id"], "error": {"code": -32601, "message": "Unsupported client request"}})

    messages = (json.loads(line) for line in server.stdout)
    request(1, "initialize", {"clientInfo": {"name": "herd", "version": "0.1"}})
    send({"method": "initialized"})
    thread = request(2, "thread/start", {"approvalPolicy": "never"})["thread"]["id"]
    turn = request(3, "turn/start", {"threadId": thread, "input": [{"type": "text", "text": prompt}],
                                    "sandboxPolicy": {"type": "externalSandbox", "networkAccess": "restricted"}})["turn"]["id"]
    usage = None
    for message in messages:
        reject_request(message)
        params = message.get("params", {})
        if params.get("threadId") != thread:
            continue
        if message.get("method") == "thread/tokenUsage/updated" and params.get("turnId") == turn:
            usage = params["tokenUsage"]["total"]
        if message.get("method") == "turn/completed" and params["turn"]["id"] == turn:
            if params["turn"]["status"] != "completed" or usage is None:
                raise RuntimeError(f"turn ended with status {params['turn']['status']}, usage available: {usage is not None}")
            print(json.dumps({"type": "turn.completed", "usage": {
                "input_tokens": usage["inputTokens"], "output_tokens": usage["outputTokens"]}}), flush=True)
            return
    raise RuntimeError("server disconnected before turn completion")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host-isolated", required=True, action="store_true",
                        help="confirm the host enforces filesystem and network isolation")
    parser.add_argument("prompt")
    args = parser.parse_args()
    with ExitStack() as stack:
        env = os.environ.copy()
        if not env.get("CODEX_SQLITE_HOME"):
            env["CODEX_SQLITE_HOME"] = stack.enter_context(tempfile.TemporaryDirectory(prefix="herd-codex-"))
        server = stack.enter_context(subprocess.Popen(
            ["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env))
        try:
            run(server, args.prompt)
        except (RuntimeError, ValueError, KeyError, OSError) as exc:
            sys.exit(str(exc))
        finally:
            server.terminate()
