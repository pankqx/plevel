"""A tiny fake Ollama server so the app can be tested without models or a GPU."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

REPLY = (
    "Here is a quick example:\n\n```python\ndef add(a, b):\n    return a + b\n```\n\n"
    "Call it with `add(1, 2)`.\n\n- fast\n- simple\n"
)


DOC_REPLY = "# Solar pumps\n\nPumps save money.\n\n## Costs\n\n- Pump: 1,20,000\n- Panels: 40,000\n"
DECK_REPLY = ("# Solar pumps\nA short talk\n\n## Why now\n- Diesel is expensive\n- Pumps got cheaper\nNotes: Start with diesel.\n\n"
              "## Costs\n- Pump\n- Panels\n")
LIBRARY = {
    "qwen2.5-coder:1.5b": {"size": 986000000, "params": "1.5B", "family": "qwen2"},
    "qwen2.5-coder:7b": {"size": 4700000000, "params": "7.6B", "family": "qwen2"},
    "nomic-embed-text:latest": {"size": 274000000, "params": "137M", "family": "nomic-bert"},
}


def scripted(body: dict) -> str:
    """An answer that fits the request, so a whole job can run without a real model."""
    said = "\n".join(m["content"] for m in body["messages"])
    last = body["messages"][-1]["content"]
    wanted = (body.get("format") or {}).get("properties", {})
    if wanted and Handler.loose:            # some versions ignore the schema for some models
        key = next(k for k in wanted if k in ("best", "parts", "problems", "sections"))
        return {"best": 'I think:\n```json\n{"best": "Answer B", "why": "Clearer.", "fixes": "none"}\n```',
                "parts": '{"parts": ["Write the code", "Explain the price"]}', "problems": "All good!",
                "sections": '{"sections": ["Why now", "Costs"]}'}[key]
    if "best" in wanted:
        return json.dumps({"why": "Answer A is right.", "best": "A", "fixes": Handler.fixes})
    if "parts" in wanted:
        return json.dumps({"parts": Handler.parts})
    if "problems" in wanted:
        return json.dumps({"problems": ["Part 2 forgets the price."]})
    if "sections" in wanted:
        return json.dumps({"title": "Solar pumps", "subtitle": "For small farms", "sections": [
            {"heading": "Why now", "covers": "diesel prices"}, {"heading": "Costs", "covers": "pump and panels"},
            {"heading": "Next steps", "covers": "who does what"}]})
    if "Somebody will use your notes" in last:
        return "- The pump costs 120000 rupees"
    if "web search that would find" in last:
        return "Search: \"solar pump subsidy 2026\""
    if "ready to become a Word file" in said:
        return DOC_REPLY
    if "as a Markdown outline" in said:
        return DECK_REPLY
    if "Write this one:" in last:
        return "# Heading again\n\n- point by " + body["model"] + "\n- second point\nNotes: say this"
    if Handler.mode == "names":
        return f"Answer from {body['model']}."
    return REPLY


class Handler(BaseHTTPRequestHandler):
    delay = 0.01
    last_chat: dict = {}   # body of the most recent /api/chat request
    log: list[dict] = []   # every /api/chat request, oldest first
    mode = ""              # "names": plain answers that say which model wrote them
    hang = 0.0             # seconds to stay silent before the first word, like a model that loads
    fail: set[str] = set()              # models that answer with an error
    no_think_option = False             # behave like a server that refuses the "think" option
    loose = False                       # ignore the JSON schema and answer sloppily
    fixes: list[str] = []
    parts: list[dict] = [{"task": "Write the code", "skill": "code"}, {"task": "Explain the price", "skill": "facts"}]
    models: dict[str, dict] = {k: dict(v) for k, v in LIBRARY.items()}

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
            self._json({"models": [{"name": n, "model": n, "size": m["size"], "details": {
                "family": m["family"], "families": [m["family"]], "parameter_size": m["params"]}}
                for n, m in Handler.models.items()]})
        elif self.path == "/api/ps":
            self._json({"models": [
                {"name": "qwen2.5-coder:7b", "model": "qwen2.5-coder:7b",
                 "size": 4700000000, "size_vram": 2820000000},
            ]})
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Ollama is running")

    def _body(self) -> dict:
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")

    def _lines(self, rows: list[dict]):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for row in rows:
            self.wfile.write((json.dumps(row) + "\n").encode())
            self.wfile.flush()

    def do_DELETE(self):
        name = self._body().get("model")
        if name not in Handler.models:
            self._json({"error": f"model '{name}' not found"}, 404)
            return
        del Handler.models[name]
        self.send_response(200)
        self.end_headers()

    def _manage(self, body: dict) -> bool:
        """The parts of the API that look after models."""
        name = body.get("model", "")
        full = name if ":" in name else name + ":latest"
        if self.path == "/api/show":
            m = Handler.models.get(full)
            if not m:
                self._json({"error": "model not found"}, 404)
            else:
                self._json({"details": {"parent_model": m.get("parent", "")}, "system": m.get("system", "You are Qwen."),
                            "parameters": "\n".join(f"{k:<30} {v}" for k, v in m.get("parameters", {}).items()),
                            "messages": m.get("messages", [])})
        elif self.path == "/api/create":
            base = Handler.models.get(body["from"])
            if not base:
                self._json({"error": f"model '{body['from']}' not found"}, 404)
                return True
            Handler.models[full] = {**base, "parent": body["from"], "system": body.get("system", ""),
                                    "parameters": body.get("parameters", {}), "messages": body.get("messages", [])}
            self._lines([{"status": "writing manifest"}, {"status": "success"}])
        elif self.path == "/api/pull":
            if "nope" in name:
                self._lines([{"status": "pulling manifest"}, {"error": "pull model manifest: file does not exist"}])
                return True
            self._lines([{"status": "pulling manifest"}] + [{"status": "pulling abc", "total": 2000000000, "completed": i * 500000000}
                                                             for i in range(5)] + [{"status": "success"}])
            Handler.models[full] = {"size": 2000000000, "params": "3B", "family": "llama"}
        else:
            return False
        return True

    def do_POST(self):
        body = self._body()
        if self._manage(body):
            return
        if self.path != "/api/chat":
            self._json({"error": "not found"}, 404)
            return
        Handler.last_chat = body
        Handler.log.append(body)
        if Handler.no_think_option and "think" in body:
            self._json({"error": f"\"{body['model']}\" does not support thinking"}, 400)
            return
        if body["model"] in Handler.fail:
            self._json({"error": "model requires more system memory (9.1 GiB) than is available"}, 500)
            return
        time.sleep(Handler.hang)
        if not body.get("stream", True):
            self._json({"model": body["model"], "done": True,
                        "message": {"role": "assistant", "content": "Test title"}})
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        words = scripted(body).split(" ")
        try:
            for i, w in enumerate(words):
                piece = w + ("" if i == len(words) - 1 else " ")
                line = {"model": body["model"], "message": {"role": "assistant", "content": piece},
                        "done": False}
                self.wfile.write((json.dumps(line) + "\n").encode())
                self.wfile.flush()
                time.sleep(self.delay)
            read = sum(len(m["content"]) for m in body["messages"]) // 4
            self.wfile.write((json.dumps({"model": body["model"], "done": True, "message": {"role": "assistant", "content": ""},
                                          "load_duration": int(Handler.hang * 1e9), "prompt_eval_count": read,
                                          "prompt_eval_duration": int(max(read, 1) * 2e6), "eval_count": len(words),
                                          "eval_duration": int(len(words) * max(self.delay, 0.001) * 1e9)}) + "\n").encode())
        except ConnectionError:         # stopped by the user
            pass


def start(port: int = 0, delay: float = 0.01) -> tuple[HTTPServer, int]:
    Handler.delay = delay
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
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
