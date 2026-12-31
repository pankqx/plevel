"""How far along is the work, and how long will it still take?

A model can't say "I am 40% done", so this is an estimate, but an honest one: it is made from how
fast each model really was on this computer. Ollama reports loading, reading and writing times with
every answer; `Pace` remembers them. The first answers use rough guesses, later ones get close.

The number never goes backwards. When more work turns up half-way (a team decides on five parts),
what is left is spread over the rest of the bar.
"""

from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path


class Pace:
    """Seconds to load, tokens per second read and written, for every model."""

    START = {"load": 6.0, "read": 350.0, "write": 11.0}

    def __init__(self, path: Path | None = None):
        self.path = path
        self.models: dict[str, dict] = {}
        self.lengths: dict[str, float] = {}         # how long answers of one kind usually are, in tokens
        self.last = ""                              # the model that answered last is probably still loaded
        if path:
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                self.models, self.lengths = dict(saved["models"]), dict(saved["lengths"])
            except (OSError, ValueError, KeyError, TypeError):
                pass

    def of(self, model: str) -> dict:
        return {**self.START, **self.models.get(model, {})}

    def learn(self, model: str, stats: dict, kind: str = "") -> None:
        """`stats`: seconds and token counts of one finished answer."""
        mine = self.models.setdefault(model, {})

        def mix(key: str, value: float, weight=0.4):
            mine[key] = round(value if key not in mine else mine[key] * (1 - weight) + value * weight, 3)
        if stats.get("load", 0) > 0.4:              # below that it was already in memory
            mix("load", stats["load"])
        if stats.get("read_tokens", 0) > 60 and stats.get("read", 0) > 0.02:
            mix("read", stats["read_tokens"] / stats["read"])
        if stats.get("write_tokens", 0) > 8 and stats.get("write", 0) > 0.02:
            mix("write", stats["write_tokens"] / stats["write"])
        if kind and stats.get("write_tokens"):
            old = self.lengths.get(kind)
            self.lengths[kind] = round(stats["write_tokens"] if old is None else old * 0.7 + stats["write_tokens"] * 0.3, 1)
        self.last = model
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps({"models": self.models, "lengths": self.lengths}), encoding="utf-8")
            except OSError:
                pass

    def usual(self, kind: str, guess: float) -> float:
        return self.lengths.get(kind, guess)


@dataclass
class Item:
    """One piece of work. Its share of the bar is the time it is expected to take."""
    key: str
    wait: float                 # seconds before the first word (loading, reading), or all of it for other work
    write: float = 0.0          # seconds of writing
    tokens: float = 0.0         # words expected
    got: int = 0
    share: float = 0.0          # for work that knows its own progress (pages opened)
    started: float = 0.0
    first: float = 0.0          # when the first word came
    done: bool = False

    @property
    def total(self) -> float:
        return max(self.wait + self.write, 0.05)

    def part(self, now: float) -> float:
        """0 to 1. Slows down instead of reaching the end when it takes longer than expected."""
        if self.done:
            return 1.0
        if not self.started:
            return 0.0
        if self.tokens <= 0:                        # not a model: searching, reading files, saving
            crawl = 1 - math.exp(-(now - self.started) / max(self.wait, 0.1))
            return min(0.97, max(self.share, self.share + (1 - self.share) * 0.25 * crawl))
        if not self.first:
            k = (now - self.started) / max(self.wait, 0.1)
            k = k * 0.9 if k < 0.8 else 0.72 + 0.26 * (1 - math.exp(-(k - 0.8) * 1.6))
            return self.wait * min(k, 0.98) / self.total
        k = self.got / self.tokens
        k = k if k < 0.75 else 0.75 + 0.23 * (1 - math.exp(-(k - 0.75) * 3))
        return (self.wait + self.write * k) / self.total


@dataclass
class Progress:
    pace: Pace = field(default_factory=Pace)
    items: list[Item] = field(default_factory=list)

    def __post_init__(self):
        self._base, self._whole, self._shown = 0.0, 0.0, 0.0
        self._lock = threading.RLock()              # the worker adds work, the window reads the number

    # ---- the worker's side --------------------------------------------
    def expect(self, key: str, model: str = "", read: float = 0, write: float = 0, seconds: float = 0) -> Item:
        """Announce work that is coming. `read` and `write` are tokens."""
        with self._lock:
            if model:
                p = self.pace.of(model)
                before = next((i.key.split("|")[-1] for i in reversed(self.items) if "|" in i.key), self.pace.last)
                load = 0.3 if before == model else p["load"]
                item = Item(f"{key}|{model}", load + read / max(p["read"], 1), write / max(p["write"], 0.2), max(write, 1))
            else:
                item = Item(key, seconds)
            self._fold()
            self.items.append(item)
            self._whole = self._left_work(time.time())
            return item

    def start(self, key: str, model: str = "", read: float = 0, write: float = 0, seconds: float = 0) -> Item:
        """Begin the announced work with this key, or work nobody announced."""
        full = f"{key}|{model}" if model else key
        with self._lock:
            item = next((i for i in self.items if i.key == full and not i.started and not i.done), None)
            if item is None:
                item = self.expect(key, model, read, write, seconds)
            item.started = time.time()
            return item

    def drop(self, key: str) -> None:
        """Announced work turned out not to be needed."""
        with self._lock:
            self._fold()
            self.items = [i for i in self.items if i.started or i.key.split("|")[0] != key]
            self._whole = self._left_work(time.time())

    def word(self, item: Item) -> None:
        if not item.first:
            item.first = time.time()
        item.got += 1

    def finish(self, item: Item) -> None:
        item.done = True

    # ---- the window's side --------------------------------------------
    def _left_work(self, now: float) -> float:
        return sum(i.total * (1 - i.part(now)) for i in self.items)

    def _fold(self):
        """New work arrives: what is on the bar stays, the rest is shared out again."""
        self._base = self._shown = self.percent() / 100

    def percent(self, now: float | None = None) -> float:
        with self._lock:
            now = now or time.time()
            if not self.items or self._whole <= 0:
                return self._shown * 100
            local = 1 - self._left_work(now) / self._whole
            self._shown = min(0.99, max(self._shown, self._base + (1 - self._base) * local))
            return self._shown * 100

    def waking(self) -> str:
        """The model that is being loaded right now, if it takes long enough to mention."""
        with self._lock:
            item = next((i for i in self.items if i.started and not i.done and "|" in i.key), None)
            model = item.key.split("|")[-1] if item else ""
            return model if item and not item.first and item.wait > 3 and self.pace.last != model else ""

    def seconds_left(self, now: float | None = None) -> float:
        with self._lock:
            return self._left_work(now or time.time())


def left_text(seconds: float) -> str:
    """Rough on purpose: "about 40 s left" is honest, "37 s" is not."""
    if seconds < 4:
        return "nearly done"
    if seconds < 55:
        return f"about {max(5, round(seconds / 5) * 5)} s left"
    if seconds < 100:
        return "about a minute left"
    return f"about {round(seconds / 60)} minutes left"
