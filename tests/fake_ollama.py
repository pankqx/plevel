"""A tiny fake Ollama server so the app can be tested without models or a GPU."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

REPLY = (
    "Here is a quick example:\n\n```python\ndef add(a, b):\n    return a + b\n```\n\n"
    "Call it with `add(1, 2)`.\n\n- fast\n- simple\n"
)


class Handler(BaseHTTPRequestHandler):
    delay = 0.01
    last_chat: dict = {}   # body of the most recent /api/chat request

    def log_message(self, *args):  # silence
        pass

    def _json(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/tags":
            self._json({"models": [
                {"name": "qwen2.5-coder:1.5b", "model": "qwen2.5-coder:1.5b", "size": 986000000},
                {"name": "qwen2.5-coder:7b", "model": "qwen2.5-coder:7b", "size": 4700000000},
            ]})
        elif self.path == "/api/ps":
            self._json({"models": [
                {"name": "qwen2.5-coder:7b", "model": "qwen2.5-coder:7b",
                 "size": 4700000000, "size_vram": 2820000000},
            ]})
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Ollama is running")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path != "/api/chat":
            self._json({"error": "not found"}, 404)
            return
        Handler.last_chat = body
        if not body.get("stream", True):
            self._json({"model": body["model"], "done": True,
                        "message": {"role": "assistant", "content": "Test title"}})
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        words = REPLY.split(" ")
        try:
            for i, w in enumerate(words):
                piece = w + ("" if i == len(words) - 1 else " ")
                line = {"model": body["model"], "message": {"role": "assistant", "content": piece},
                        "done": False}
                self.wfile.write((json.dumps(line) + "\n").encode())
                self.wfile.flush()
                time.sleep(self.delay)
            self.wfile.write((json.dumps({"model": body["model"], "done": True,
                                          "message": {"role": "assistant", "content": ""}}) + "\n").encode())
        except (BrokenPipeError, ConnectionResetError):
            pass


def start(port: int = 0, delay: float = 0.01) -> tuple[HTTPServer, int]:
    Handler.delay = delay
    server = HTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


# ---- a fake llama-server (the optional "deep brain") ------------------------
DEEP_REPLY = "Deep answer: use a set for O(1) lookups."


class DeepHandler(BaseHTTPRequestHandler):
    last_chat: dict = {}

    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self._json({"status": "ok"})
        elif self.path == "/v1/models":
            self._json({"data": [{"id": "/models/Qwen3.6-35B-A3B-UD-IQ3_XXS.gguf"}]})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path != "/v1/chat/completions":
            self._json({"error": "not found"}, 404)
            return
        DeepHandler.last_chat = body
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for i in range(0, len(DEEP_REPLY), 6):
            chunk = {"choices": [{"delta": {"content": DEEP_REPLY[i:i + 6]}}]}
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")


def start_deep(port: int = 0) -> tuple[HTTPServer, int]:
    server = HTTPServer(("127.0.0.1", port), DeepHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]
