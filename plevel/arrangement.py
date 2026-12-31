"""How somebody arranged a map: shape, colours, sizes, names, notes and connections.

Pure Python. `MapView` changes it, the window saves it with the chat, and every change can be
taken back. Cards are named by their key: "q12" a question, "q12#2" a part of its answer, "n1" a note.
"""

from __future__ import annotations

import json

SHAPES = ("columns", "tree", "sides")
PAINTS = ("one", "branch")
GROUNDS = ("grain", "dots", "plain")
INKS = ("leaf", "honey", "sky", "clay", "plum", "slate")        # besides the plain card; colours are in theme.py
MIN_W, MAX_W, MIN_H, MAX_H = 200, 820, 64, 1600
NOTE_W = 240
STEPS = 80                      # how many changes can be taken back


class Arrangement:
    def __init__(self, saved: dict | None = None, shape: str = "columns", paint: str = "one", ground: str = "grain"):
        self._back: list[str] = []
        self._forth: list[str] = []
        self.shape, self.paint, self.ground = shape, paint, ground
        self.folded: set[str] = set()
        self.moved: dict[str, dict[str, list[float]]] = {}      # shape -> card -> how far it was dragged
        self.looks: dict[str, dict] = {}        # card -> name, ink, deep (the ink holds for its branch), w, h
        self.notes: list[dict] = []             # key, text, x, y
        self.links: list[list[str]] = []        # pairs of cards somebody connected
        self.read(saved or {})

    # ---- saving -------------------------------------------------------
    def read(self, d: dict) -> None:
        """Take over what was saved. Anything odd in it is left out instead of breaking the map."""
        def pick(key, allowed, now):
            return d.get(key) if d.get(key) in allowed else now
        self.shape = pick("shape", SHAPES, self.shape)
        self.paint = pick("paint", PAINTS, self.paint)
        self.ground = pick("ground", GROUNDS, self.ground)
        self.folded = set(d.get("folded") or [])
        moved = d.get("moved") or ({"columns": d["offsets"]} if d.get("offsets") else {})   # "offsets": before there were shapes
        self.moved = {s: {k: [float(v[0]), float(v[1])] for k, v in m.items()} for s, m in moved.items() if s in SHAPES}
        self.looks = {k: dict(v) for k, v in (d.get("looks") or {}).items() if v}
        self.notes = [{"key": str(n["key"]), "text": str(n["text"]), "x": float(n["x"]), "y": float(n["y"])}
                      for n in d.get("notes") or []]
        self.links = [[a, b] for a, b in d.get("links") or [] if a != b]

    def saved(self) -> dict:
        return {"shape": self.shape, "paint": self.paint, "ground": self.ground, "folded": sorted(self.folded),
                "moved": {s: m for s, m in self.moved.items() if m}, "looks": self.looks, "notes": self.notes, "links": self.links}

    # ---- taking back --------------------------------------------------
    def remember(self) -> None:
        """Call before a change."""
        now = json.dumps(self.saved())
        if not self._back or self._back[-1] != now:
            self._back = (self._back + [now])[-STEPS:]
        self._forth.clear()

    def _go(self, there: list[str], back: list[str]) -> bool:
        now = json.dumps(self.saved())
        while there and there[-1] == now:           # a change that changed nothing
            there.pop()
        if not there:
            return False
        back.append(now)
        self.read(json.loads(there.pop()))
        return True

    def undo(self) -> bool:
        return self._go(self._back, self._forth)

    def redo(self) -> bool:
        return self._go(self._forth, self._back)

    # ---- changes ------------------------------------------------------
    @property
    def offsets(self) -> dict[str, list[float]]:
        """How far cards were dragged, in the shape that is on screen."""
        return self.moved.setdefault(self.shape, {})

    def look(self, key: str, **change) -> None:
        """Set name, ink, deep, w or h of a card. None takes it away again."""
        mine = {**self.looks.get(key, {}), **change}
        mine = {k: v for k, v in mine.items() if v not in (None, "", False)}
        if mine:
            self.looks[key] = mine
        else:
            self.looks.pop(key, None)

    def size(self, key: str, w: float | None, h: float | None) -> None:
        self.look(key, w=None if w is None else round(max(MIN_W, min(MAX_W, w))),
                  h=None if h is None else round(max(MIN_H, min(MAX_H, h))))

    def add_note(self, text: str, x: float, y: float) -> str:
        n = 1 + max((int(n["key"][1:]) for n in self.notes), default=0)
        self.notes.append({"key": f"n{n}", "text": text, "x": round(x, 1), "y": round(y, 1)})
        return f"n{n}"

    def note(self, key: str) -> dict | None:
        return next((n for n in self.notes if n["key"] == key), None)

    def linked(self, key: str) -> list[str]:
        """The cards connected with this one."""
        return [b if a == key else a for a, b in self.links if key in (a, b)]

    def link(self, a: str, b: str) -> bool:
        """Connect two cards, or take the connection away if there is one."""
        if a == b:
            return False
        if b in self.linked(a):
            self.links = [p for p in self.links if set(p) != {a, b}]
            return False
        self.links.append([a, b])
        return True

    def forget(self, keys) -> None:
        """These cards are gone."""
        gone = set(keys)
        self.folded -= gone
        for m in self.moved.values():
            for k in gone & set(m):
                del m[k]
        for k in gone & set(self.looks):
            del self.looks[k]
        self.notes = [n for n in self.notes if n["key"] not in gone]
        self.links = [p for p in self.links if not gone & set(p)]


def paint_all(roots: list, state: Arrangement) -> None:
    """Give every node its name, size and ink. A colour set for a branch holds for what grew from it;
    with paint "branch" every branch of a stem gets its own, unless somebody chose another."""
    todo = [(r, "", 0) for r in reversed(roots)]
    while todo:
        n, handed, depth = todo.pop()
        mine = state.looks.get(n.key, {})
        note = bool(n.meta.get("note"))
        n.name = mine.get("name", "")
        n.title = n.name or n.title
        n.w = float(mine.get("w", NOTE_W if note else n.w))
        n.want_h = float(mine.get("h", 0))
        n.ink = mine.get("ink") or handed or ("honey" if note else "")
        for i, c in enumerate(n.grown()):
            down = mine.get("ink") if mine.get("deep") else handed
            if not down and depth == 0 and state.paint == "branch":
                down = INKS[i % len(INKS)]
            todo.append((c, down or "", depth + 1))
