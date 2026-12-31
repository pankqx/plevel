"""Talks to the local models. Streaming runs on a background thread.

Two brains, both on this machine:
  fast  Ollama (OLLAMA_HOST, default 127.0.0.1:11434), the usual small models
  deep  an optional llama-server on 127.0.0.1:8090 (PLEVEL_DEEP_HOST; "off"
        disables it), e.g. Qwen3.6-35B-A3B started with `roamsa-deep start`.
        It shows up in the model list as "deep · <name>" while it is running.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

import ollama
from PySide6.QtCore import Signal

from .progress import Progress
from .system import WINDOWS
from .task import Thread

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


class Stopped(Exception):
    """The user pressed Stop."""


class ModelError(Exception):
    """The model server answered with an error, in words worth showing."""


class Call:
    """One streaming request to a local model: loop over it to get the text.

        for piece in Call("qwen2.5-coder:1.5b", messages): ...

    cancel() may be called from another thread at any time. It closes the connection, so the
    server stops working at once, even while it is still loading the model or reading a long
    prompt and has not sent a single word yet.

    schema      JSON schema the answer must follow (both servers enforce it)
    think       False skips the hidden reasoning of models that have one; None leaves it alone
    release     True unloads the model afterwards, to make room for a different one
    """

    def __init__(self, model: str, messages: list[dict], options: dict | None = None,
                 host: str = "", schema: dict | None = None, think: bool | None = None,
                 release: bool = False, on_think=None):
        self.model, self.messages, self.options = model, messages, dict(options or {})
        self.host = host or DEFAULT_HOST
        self.schema, self.think, self.release = schema, think, release
        self.on_think = on_think
        self.cancelled = False
        self.cut = False                # the answer stopped at num_predict, not at its natural end
        self.stats: dict = {}           # seconds and tokens, as the server measured them
        self._sock: socket.socket | None = None

    def cancel(self) -> None:
        self.cancelled = True
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)     # wakes the thread that is waiting to read
            except OSError:
                pass
            if WINDOWS:                             # there the reader sleeps on until the socket is gone
                try:
                    socket.close(sock.detach())
                except OSError:
                    pass

    def text(self) -> str:
        return "".join(self)

    def __iter__(self):
        started = False
        try:
            for piece in self._stream():
                started = True
                yield piece
        except ModelError as exc:
            if started or self.think is None or "think" not in str(exc).lower():
                raise
            self.think = None           # some versions refuse the option for models that can't think
            yield from self._stream()

    def _stream(self):
        deep = is_deep(self.model)
        url = urllib.parse.urlparse(DEEP_HOST.rstrip("/") if deep else api_base(self.host))
        path, body = self._deep_body() if deep else self._ollama_body()
        kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        conn = kind(url.hostname, url.port, timeout=900)    # loading a big model takes minutes
        try:
            conn.connect()
            self._sock = conn.sock
            if self.cancelled:
                return
            conn.request("POST", url.path.rstrip("/") + path, json.dumps(body).encode(),
                         {"Content-Type": "application/json", "Connection": "close"})
            resp = conn.getresponse()
            if resp.status != 200:
                raise ModelError(_error_text(resp.read(), resp.status))
            for raw in resp:
                if self.cancelled:
                    return
                piece = self._deep_piece(raw) if deep else self._ollama_piece(raw)
                if piece:
                    yield piece
        except (OSError, http.client.HTTPException) as exc:
            if self.cancelled:
                return
            raise ModelError(f"lost the connection to {url.netloc}: {exc}") from exc
        finally:
            self._sock = None
            conn.close()

    # ---- the two dialects ---------------------------------------------
    def _ollama_body(self):
        body: dict = {"model": self.model, "messages": self.messages, "options": self.options, "stream": True}
        if self.schema:
            body["format"] = self.schema
        if self.think is not None:
            body["think"] = self.think
        if self.release:
            body["keep_alive"] = 0
        return "/api/chat", body

    def _ollama_piece(self, raw: bytes) -> str:
        line = raw.strip()
        if not line:
            return ""
        d = json.loads(line)
        if d.get("error"):
            raise ModelError(str(d["error"]))
        self.cut = self.cut or d.get("done_reason") == "length"
        if d.get("done") and d.get("eval_duration"):
            self.stats = {"load": d.get("load_duration", 0) / 1e9,
                          "read": d.get("prompt_eval_duration", 0) / 1e9, "read_tokens": d.get("prompt_eval_count", 0),
                          "write": d["eval_duration"] / 1e9, "write_tokens": d.get("eval_count", 0)}
        msg = d.get("message") or {}
        if msg.get("thinking") and self.on_think:
            self.on_think(msg["thinking"])
        return msg.get("content") or ""

    def _deep_body(self):
        body = {
            "messages": self.messages, "stream": True,
            "temperature": self.options.get("temperature", 0.7),
            # quick answers on a laptop: skip Qwen's hidden reasoning pass
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if self.options.get("num_predict"):
            body["max_tokens"] = self.options["num_predict"]
        if self.schema:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "answer", "schema": self.schema}}
        return "/v1/chat/completions", body

    def _deep_piece(self, raw: bytes) -> str:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
            return ""
        try:
            d = json.loads(line[5:])
        except ValueError:
            return ""
        self.cut = self.cut or any(c.get("finish_reason") == "length" for c in d.get("choices", []))
        t = d.get("timings")
        if t:                           # llama-server sends these with the last piece
            self.stats = {"read": t.get("prompt_ms", 0) / 1000, "read_tokens": t.get("prompt_n", 0),
                          "write": t.get("predicted_ms", 0) / 1000, "write_tokens": t.get("predicted_n", 0)}
        return "".join((c.get("delta") or {}).get("content") or "" for c in d.get("choices", []))


def follow(call: Call, progress: Progress, item, kind: str = ""):
    """Loop over a call like over the call itself, while `progress` learns how fast it goes."""
    began, first, n = time.time(), 0.0, 0
    say_thought = call.on_think

    def thought(piece):                 # hidden reasoning is work too, so it moves the bar
        progress.word(item)
        if say_thought:
            say_thought(piece)
    call.on_think = thought
    try:
        for piece in call:
            first = first or time.time()
            n += 1
            progress.word(item)
            yield piece
    finally:
        progress.finish(item)
        if n and not call.cancelled:
            asked = sum(len(m.get("content") or "") for m in call.messages) / 3.5
            progress.pace.learn(call.model, call.stats or {
                "read": first - began, "read_tokens": asked, "write": time.time() - first, "write_tokens": item.got}, kind)


def _error_text(raw: bytes, status: int) -> str:
    try:
        err = json.loads(raw).get("error")
        return str(err.get("message") if isinstance(err, dict) else err)
    except (ValueError, AttributeError):
        return f"the model server answered with status {status}"


def make_client(host: str = DEFAULT_HOST) -> ollama.Client:
    return ollama.Client(host=host)


def api_base(host: str = DEFAULT_HOST) -> str:
    """The address with its port filled in, worked out the same way the ollama library does."""
    return str(make_client(host)._client.base_url).rstrip("/")


# ---------------------------------------------------------------- models
@dataclass
class ModelInfo:
    """What Plevel knows about an installed model."""
    name: str
    size: int = 0                   # bytes on disk
    params: str = ""                # "7.6B"
    parent: str = ""                # the model it was built on, if somebody made it here
    system: str = ""                # its own instructions
    options: dict = field(default_factory=dict)      # its own temperature, num_ctx, ...
    example: tuple[str, str] = ("", "")

    @property
    def custom(self) -> bool:
        return bool(self.parent)

    @property
    def coder(self) -> bool:
        return bool(re.search(r"cod(e|er|ing)\b|coder|starcoder|devstral", f"{self.name} {self.parent}", re.I))

    @property
    def label(self) -> str:
        return self.name.removesuffix(":latest")


def can_chat(name: str, families: list[str] | None = None) -> bool:
    """Embedding models (nomic-embed-text, bge, ...) turn text into numbers; they can't answer."""
    if any("bert" in f for f in families or []):
        return False
    return not re.search(r"embed|(^|/)(bge|e5|gte|minilm)", name, re.I)


def _get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def installed(host: str = DEFAULT_HOST) -> list[ModelInfo]:
    """Installed chat models, or raise on connection failure."""
    found = []
    for m in _get(make_client(host).list(), "models") or []:
        name = _get(m, "model") or _get(m, "name")
        details = _get(m, "details") or {}
        if not can_chat(name, _get(details, "families")):
            continue
        found.append(ModelInfo(name, int(_get(m, "size") or 0), _get(details, "parameter_size") or ""))
    return sorted(found, key=lambda i: i.name)


def list_models(host: str = DEFAULT_HOST) -> list[str]:
    """Names of the installed chat models, or raise on connection failure."""
    return [m.name for m in installed(host)]


def _api(host: str, path: str, body: dict, method: str = "POST"):
    """One plain request to Ollama. Yields each JSON line of the reply."""
    req = urllib.request.Request(api_base(host) + path, data=json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with _OPENER.open(req, timeout=900) as r:
            for raw in r:
                if raw.strip():
                    d = json.loads(raw)
                    if d.get("error"):
                        raise ModelError(str(d["error"]))
                    yield d
    except urllib.error.HTTPError as exc:
        raise ModelError(_error_text(exc.read(), exc.code)) from exc
    except (OSError, ValueError) as exc:
        raise ModelError(f"can't reach Ollama: {exc}") from exc


def parse_parameters(text: str) -> dict:
    """Ollama describes a model's settings as lines like `temperature    0.4`."""
    out: dict = {}
    for line in (text or "").splitlines():
        key, _, value = line.strip().partition(" ")
        if key in ("temperature", "top_p", "repeat_penalty"):
            out[key] = float(value)
        elif key in ("num_ctx", "num_predict"):
            out[key] = int(float(value))
    return out


def describe(info: ModelInfo, host: str = DEFAULT_HOST) -> ModelInfo:
    """Fill in what only /api/show knows. Instructions are read only from models made here:
    downloaded ones ship a stock sentence that Plevel has always replaced with its own."""
    d = next(_api(host, "/api/show", {"model": info.name}), {})
    info.parent = (d.get("details") or {}).get("parent_model") or ""
    if info.parent:                     # somebody made this one on this laptop
        info.system = d.get("system") or ""
        info.options = parse_parameters(d.get("parameters") or "")
        said = {m.get("role"): m.get("content", "") for m in d.get("messages") or []}
        info.example = (said.get("user", ""), said.get("assistant", ""))
    if info.parent.startswith("/") or "sha256" in info.parent:
        info.parent = ""                # made from a GGUF file: it keeps its instructions, but has no base to edit
    return info


def clean_name(text: str) -> str:
    """Turn "My Helper!" into a name Ollama accepts: my-helper."""
    name = re.sub(r"[^a-z0-9._:/-]+", "-", text.strip().lower()).strip("-._:/")
    return name[:60]


def create_model(host: str, name: str, base: str, system: str, options: dict,
                 example: tuple[str, str] = ("", ""), progress=lambda text, share: None) -> None:
    """Make (or replace) a model that is `base` plus your own instructions and settings."""
    body: dict = {"model": name, "from": base, "stream": True, "parameters": options}
    if system.strip():
        body["system"] = system.strip()
    if example[0].strip() and example[1].strip():
        body["messages"] = [{"role": "user", "content": example[0].strip()},
                            {"role": "assistant", "content": example[1].strip()}]
    for d in _api(host, "/api/create", body):
        progress(str(d.get("status", "")), None)


def pull_model(host: str, name: str, progress=lambda text, share: None, stop=lambda: False) -> None:
    """Download a model. Ollama does the downloading; stopping keeps what already arrived."""
    for d in _api(host, "/api/pull", {"model": name, "stream": True}):
        if stop():
            raise Stopped()
        total, done = d.get("total") or 0, d.get("completed") or 0
        if total:
            progress(f"Downloading, {done / 1e9:.1f} of {total / 1e9:.1f} GB", done / total)
        else:
            progress(str(d.get("status", "")).capitalize(), None)


def delete_model(host: str, name: str) -> None:
    for _ in _api(host, "/api/delete", {"model": name}, "DELETE"):
        pass


# --------------------------------------------------------------- workers
class ModelListWorker(Thread):
    done = Signal(list)             # names, for the dropdown
    details = Signal(dict)          # name -> ModelInfo; always sent just before `done`
    failed = Signal(str)

    def __init__(self, host: str = DEFAULT_HOST):
        super().__init__()
        self.host = host

    def run(self):
        deep = deep_model()
        found = {DEEP_PREFIX + deep: ModelInfo(DEEP_PREFIX + deep)} if deep else {}
        try:
            mine = {m.name: m for m in installed(self.host)}
        except Exception as exc:  # connection refused, etc.
            if not found:
                self.failed.emit(str(exc))
                return
            mine = {}                      # Ollama is down but the deep brain is up
        for info in mine.values():
            try:
                describe(info, self.host)
            except ModelError:
                pass                       # an old Ollama: the name alone still works
        found = {**mine, **found}
        self.details.emit(found)
        self.done.emit(list(found))


class ChatWorker(Thread):
    """Streams one assistant reply. Call stop() to cancel."""

    token = Signal(str)
    thinking = Signal(str)              # pieces of the hidden reasoning some models do first
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, model: str, messages: list[dict], options: dict,
                 host: str = DEFAULT_HOST, progress: Progress | None = None, kind: str = ""):
        super().__init__()
        self.call = Call(model, messages, options, host, on_think=self.thinking.emit)
        self.progress, self.kind = progress or Progress(), kind

    def stop(self):
        self.call.cancel()

    def run(self):
        parts: list[str] = []
        try:
            read = sum(len(m["content"]) for m in self.call.messages) / 3.5
            item = self.progress.start("answer", self.call.model, read, self.progress.pace.usual(self.kind, 220))
            for piece in follow(self.call, self.progress, item, self.kind):
                parts.append(piece)
                self.token.emit(piece)
        except Exception as exc:
            if not parts:
                self.failed.emit(str(exc))
                return
            # keep what we got, but report the interruption
            self.failed.emit(f"{exc}\n\n(Partial reply kept.)")
        self.finished_ok.emit("".join(parts))


class JobWorker(Thread):
    """Runs a `jobs.Runner`. It has the same signals as ChatWorker, plus the steps."""

    token = Signal(str)
    thinking = Signal(str)
    step = Signal(int, dict)            # step number and how it looks now
    result = Signal(dict)               # how the answer was made; sent before finished_ok
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, job, host: str = DEFAULT_HOST, progress: Progress | None = None):
        super().__init__()
        from .jobs import Board, Runner
        self.parts: list[str] = []
        self.runner = Runner(job, host, Board(self.step.emit), self._say, progress)

    def _say(self, piece: str):
        self.parts.append(piece)
        self.token.emit(piece)

    def stop(self):
        self.runner.stop()

    def run(self):
        try:
            text, meta = self.runner.run()
        except Stopped:
            text, meta = "".join(self.parts), self.runner.meta()
            if not text.strip() and any(s["kind"] == "work" and s["text"] for s in meta["steps"]):
                text = "Stopped before the final answer. Open a step above to read what each model wrote."
        except Exception as exc:
            text, meta = "".join(self.parts), self.runner.meta()
            self.failed.emit(f"{exc}\n\n(Partial reply kept.)" if text.strip() else str(exc))
            if not text.strip():
                return
        for s in meta["steps"]:
            if s["state"] in ("run", "wait"):
                s.update(state="fail", note="stopped")
        self.result.emit(meta)
        self.finished_ok.emit(text)


class TitleWorker(Thread):
    """Asks the model for a short chat title (best effort)."""

    title = Signal(str)

    def __init__(self, model: str, first_user_message: str, host: str = DEFAULT_HOST, num_ctx: int = 0):
        super().__init__()
        self.model, self.text, self.host, self.num_ctx = model, first_user_message, host, num_ctx

    def run(self):
        prompt = ("Write a title of at most 5 words for a chat that starts with the "
                  "message below. Reply with only the title, no quotes.\n\n" + self.text[:600])
        options = {"temperature": 0.2, "num_predict": 24}
        if self.num_ctx:
            options["num_ctx"] = self.num_ctx       # a different size would make Ollama reload the model
        try:
            text = Call(self.model, [{"role": "user", "content": prompt}], options, self.host,
                        think=False).text()
            text = text.strip().strip('"\'').splitlines()[0][:60]
            if text:
                self.title.emit(text)
        except Exception:
            pass
