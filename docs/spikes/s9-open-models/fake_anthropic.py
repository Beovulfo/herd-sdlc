#!/usr/bin/env python3
"""A scripted stand-in for an open model behind an Anthropic-compatible endpoint (spike S9).

  FAKE_STEPS='["cmd 1", "cmd 2"]' python3 fake_anthropic.py PORT

Each /v1/messages request that offers the Bash tool gets the next command from FAKE_STEPS as a Bash tool call
(the step is the number of tool results in the request); after the last one, or without Bash, it ends the turn.
It names its model as the request does, as Ollama does. Streaming (SSE) and plain JSON replies. No model runs:
it tests the plumbing between Claude Code, Herd and the evals runner, not a model's skill.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def tool_results(body):
    return sum(1 for m in body.get("messages", []) if isinstance(m.get("content"), list)
               for c in m["content"] if c.get("type") == "tool_result")


def reply(body, steps):
    """(message, stop_reason) for one request."""
    i = tool_results(body)
    if any(t.get("name") == "Bash" for t in body.get("tools", [])) and i < len(steps):
        block, stop = {"type": "tool_use", "id": f"toolu_{i}", "name": "Bash",
                       "input": {"command": steps[i], "description": f"step {i + 1}"}}, "tool_use"
    else:
        block, stop = {"type": "text", "text": "done"}, "end_turn"
    return {"id": f"msg_{i}", "type": "message", "role": "assistant", "model": body.get("model", "open-model"),
            "content": [block], "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5}}


def events(msg):
    """The SSE events of a streamed message."""
    block = msg["content"][0]
    if block["type"] == "text":
        start, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": block["text"]}
    else:
        start, delta = {**block, "input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
    yield "message_start", {"type": "message_start", "message": {**msg, "content": [], "stop_reason": None}}
    yield "content_block_start", {"type": "content_block_start", "index": 0, "content_block": start}
    yield "content_block_delta", {"type": "content_block_delta", "index": 0, "delta": delta}
    yield "content_block_stop", {"type": "content_block_stop", "index": 0}
    yield "message_delta", {"type": "message_delta", "usage": {"output_tokens": 5},
                            "delta": {"stop_reason": msg["stop_reason"], "stop_sequence": None}}
    yield "message_stop", {"type": "message_stop"}


class Handler(BaseHTTPRequestHandler):
    steps = []

    def log_message(self, *args):
        pass

    def do_GET(self):  # /v1/models, as LM Studio and Ollama list them; evals/open_model.py checks it
        self.send_json({"data": [{"id": m} for m in os.environ.get("FAKE_MODELS", "qwen/qwen4-35b-a3b").split(",")]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if "count_tokens" in self.path:
            return self.send_json({"input_tokens": 100})
        msg = reply(body, self.steps)
        if not body.get("stream"):
            return self.send_json(msg)
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for name, data in events(msg):
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())

    def send_json(self, data):
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    Handler.steps = json.loads(os.environ["FAKE_STEPS"])
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
