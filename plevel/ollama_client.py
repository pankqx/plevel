"""Talks to the local models. Streaming runs on a background thread.

Two brains, both on this machine:
  fast  Ollama (OLLAMA_HOST, default 127.0.0.1:11434), the usual small models
  deep  an optional llama-server on 127.0.0.1:8090 (PLEVEL_DEEP_HOST; "off"
        disables it), e.g. Qwen3.6-35B-A3B started with `roamsa-deep start`.
        It shows up in the model list as "deep · <name>" while it is running.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

import ollama
from PySide6.QtCore import QObject, QThread, Signal

DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
if not DEFAULT_HOST.startswith("http"):
    DEFAULT_HOST = "http://" + DEFAULT_HOST

DEEP_HOST = os.environ.get("PLEVEL_DEEP_HOST", "http://127.0.0.1:8090")
DEEP_PREFIX = "deep · "
# local requests must never go through an HTTP proxy
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _local(url: str) -> bool:
    return (urllib.parse.urlparse(url).hostname or "") in ("127.0.0.1", "localhost", "::1")


def deep_model(host: str | None = None) -> str | None:
    """Name of the model the local llama-server serves, or None if it isn't up."""
    host = (host or DEEP_HOST).rstrip("/")
    if host.lower() == "off" or not _local(host):
        return None
    try:
        with _OPENER.open(host + "/health", timeout=1.0) as r:
            if json.loads(r.read() or b"{}").get("status") != "ok":
                return None
        with _OPENER.open(host + "/v1/models", timeout=1.0) as r:
            data = (json.loads(r.read() or b"{}").get("data") or [{}])
        name = os.path.basename(str(data[0].get("id", "deep")))
        return name[:-5] if name.endswith(".gguf") else name
    except (OSError, ValueError, urllib.error.URLError):
        return None


def is_deep(model: str) -> bool:
    return model.startswith(DEEP_PREFIX)


def deep_stream(messages: list[dict], options: dict, host: str | None = None, stop=lambda: False):
    """Yield text pieces from the deep brain's OpenAI-compatible endpoint."""
    host = (host or DEEP_HOST).rstrip("/")
    body = {
        "messages": messages, "stream": True,
        "temperature": options.get("temperature", 0.7),
        # quick answers on a laptop: skip Qwen's hidden reasoning pass
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if options.get("num_predict"):
        body["max_tokens"] = options["num_predict"]
    req = urllib.request.Request(host + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with _OPENER.open(req, timeout=600) as r:
        for raw in r:
            if stop():
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                d = json.loads(payload)
            except ValueError:
                continue
            for ch in d.get("choices", []):
                piece = (ch.get("delta") or {}).get("content")
                if piece:
                    yield piece


def make_client(host: str = DEFAULT_HOST) -> ollama.Client:
    return ollama.Client(host=host)


def list_models(host: str = DEFAULT_HOST) -> list[str]:
    """Return installed model names, or raise on connection failure."""
    resp = make_client(host).list()
    models = resp["models"] if isinstance(resp, dict) else resp.models
    names = []
    for m in models:
        name = m["model"] if isinstance(m, dict) else (getattr(m, "model", None) or m.name)
        names.append(name)
    return sorted(names)


class ModelListWorker(QThread):
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, host: str = DEFAULT_HOST):
        super().__init__()
        self.host = host

    def run(self):
        deep = deep_model()
        extra = [DEEP_PREFIX + deep] if deep else []
        try:
            self.done.emit(list_models(self.host) + extra)
        except Exception as exc:  # connection refused, etc.
            if extra:
                self.done.emit(extra)     # Ollama is down but the deep brain is up
            else:
                self.failed.emit(str(exc))


class ChatWorker(QThread):
    """Streams one assistant reply. Call stop() to cancel."""

    token = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, model: str, messages: list[dict], options: dict,
                 host: str = DEFAULT_HOST):
        super().__init__()
        self.model = model
        self.messages = messages
        self.options = options
        self.host = host
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        parts: list[str] = []
        if is_deep(self.model):
            try:
                for piece in deep_stream(self.messages, self.options, stop=lambda: self._stop):
                    parts.append(piece)
                    self.token.emit(piece)
            except Exception as exc:
                if parts:
                    self.failed.emit(f"{exc}\n\n(Partial reply kept.)")
                    self.finished_ok.emit("".join(parts))
                else:
                    self.failed.emit(f"The deep brain at {DEEP_HOST} did not answer: {exc}")
                return
            self.finished_ok.emit("".join(parts))
            return
        try:
            stream = make_client(self.host).chat(
                model=self.model,
                messages=self.messages,
                options=self.options,
                stream=True,
            )
            for chunk in stream:
                if self._stop:
                    break
                msg = chunk["message"] if isinstance(chunk, dict) else chunk.message
                piece = msg["content"] if isinstance(msg, dict) else msg.content
                if piece:
                    parts.append(piece)
                    self.token.emit(piece)
        except Exception as exc:
            if parts:
                # keep what we got, but report the interruption
                self.failed.emit(f"{exc}\n\n(Partial reply kept.)")
                self.finished_ok.emit("".join(parts))
            else:
                self.failed.emit(str(exc))
            return
        self.finished_ok.emit("".join(parts))


class TitleWorker(QThread):
    """Asks the model for a short chat title (best effort)."""

    title = Signal(str)

    def __init__(self, model: str, first_user_message: str, host: str = DEFAULT_HOST):
        super().__init__()
        self.model = model
        self.text = first_user_message
        self.host = host

    def run(self):
        prompt = ("Write a title of at most 5 words for a chat that starts with the "
                  "message below. Reply with only the title, no quotes.\n\n" + self.text[:600])
        if is_deep(self.model):
            try:
                text = "".join(deep_stream([{"role": "user", "content": prompt}],
                                           {"temperature": 0.2, "num_predict": 16}))
                text = text.strip().strip('"\'').splitlines()[0][:60]
                if text:
                    self.title.emit(text)
            except Exception:
                pass
            return
        try:
            resp = make_client(self.host).chat(
                model=self.model,
                messages=[{
                    "role": "user",
                    "content": "Write a title of at most 5 words for a chat that starts with the "
                               "message below. Reply with only the title, no quotes.\n\n"
                               + self.text[:600],
                }],
                options={"temperature": 0.2, "num_predict": 16},
            )
            msg = resp["message"] if isinstance(resp, dict) else resp.message
            text = msg["content"] if isinstance(msg, dict) else msg.content
            text = text.strip().strip('"\'').splitlines()[0][:60]
            if text:
                self.title.emit(text)
        except Exception:
            pass
