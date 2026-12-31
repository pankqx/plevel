"""A chat as a plant: questions with their answers, what continues from them and what branches off.

Pure Python. `build()` turns the saved messages into cards, `arrange()` decides where they stand.

  * a follow-up grows downward, in the same column
  * a second question about the same card branches off to the right
  * an answer with headings opens into one card per heading, beside it
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CARD_W, GAP_X, GAP_Y = 340, 60, 30


@dataclass
class Node:
    key: str                        # "q12" a question and its answer; "q12#2" the third part of that answer
    title: str
    body: str = ""
    ask_id: int = 0
    answer_id: int = 0
    section: str = ""               # the heading, for a part
    meta: dict = field(default_factory=dict)
    state: str = ""                 # "", wait, run, fail
    parts: list["Node"] = field(default_factory=list)       # headings of the answer
    sides: list["Node"] = field(default_factory=list)       # questions that branch off
    flow: "Node | None" = None      # the question that continues from here
    above: "Node | None" = None     # what it grew from
    col: int = 0
    y: float = 0.0
    h: float = 120.0
    folded: bool = False

    def grown(self) -> list["Node"]:
        return self.parts + self.sides + ([self.flow] if self.flow else [])

    def everything(self) -> list["Node"]:
        out = []
        for n in self.grown():
            out += [n, *n.everything()]
        return out


def split_sections(text: str, always: bool = False) -> tuple[str, list[tuple[str, str]]]:
    """(what comes first, [(heading, text), ...]). Headings inside code don't count. A short answer
    stays in one piece unless `always` is set."""
    lines, fence, heads = text.split("\n"), False, []
    for i, ln in enumerate(lines):
        if re.match(r"^\s{0,3}(```|~~~)", ln):
            fence = not fence
        elif not fence and (m := re.match(r"^(#{1,4}) +(.+?)\s*#*$", ln)):
            heads.append((i, len(m.group(1)), m.group(2).strip()))
    level = next((lv for lv in range(1, 5) if sum(h[1] == lv for h in heads) >= 2), 0)
    if not level or (not always and len(text) < 700):
        return text, []
    marks = [h for h in heads if h[1] == level]
    intro = "\n".join(ln for ln in lines[:marks[0][0]] if not re.match(r"^#{1,4} ", ln)).strip()
    parts = []
    for n, (i, _, title) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(lines)
        parts.append((re.sub(r"[*_`]", "", title), "\n".join(lines[i + 1:end]).strip()))
    return intro, parts


def title_of(text: str, limit: int = 140) -> str:
    """The first line of a question, without pasted files or code."""
    head = re.split(r"\n\s*\n?(?:```|File: )", text.strip(), maxsplit=1)[0].strip() or text.strip()
    line = " ".join(head.split())
    return line if len(line) <= limit else line[:limit].rsplit(" ", 1)[0] + "…"


def section_text(answer: str, heading: str) -> str:
    """The part of an answer that stands under a heading."""
    for title, body in split_sections(answer, always=True)[1]:
        if title == heading:
            return f"{title}\n\n{body}"
    return answer


def build(rows: list[dict], live: dict | None = None) -> list[Node]:
    """`rows`: id, role, content, meta, parent. `live`: the answer being written now, as
    {"ask": id, "text": ..., "steps": [...]}."""
    answers = {r["parent"]: r for r in rows if r["role"] == "assistant"}
    by_answer: dict[int, Node] = {}
    by_ask: dict[int, Node] = {}
    roots: list[Node] = []
    for r in rows:
        if r["role"] != "user":
            continue
        n = Node(f"q{r['id']}", title_of(r["content"]), ask_id=r["id"], meta={"ask": r["meta"]})
        a = answers.get(r["id"])
        if a:
            n.answer_id, n.meta = a["id"], {**a["meta"], "ask": r["meta"]}
            _open_answer(n, a["content"], a["meta"], r["meta"])
            by_answer[a["id"]] = n
        elif live and live["ask"] == r["id"]:
            _open_live(n, live)
        by_ask[r["id"]] = n
        above = by_answer.get(r["parent"]) or by_ask.get(r["parent"])
        if above is None:
            roots.append(n)
            continue
        part = next((p for p in above.parts if p.section == r["meta"].get("section")), None)
        if part:
            n.above = part
            part.sides.append(n)
        elif above.flow is None:
            n.above, above.flow = above, n
        else:
            n.above = above
            above.sides.append(n)
    return roots


def _open_answer(n: Node, text: str, meta: dict, asked: dict):
    intro, parts = (text, []) if meta.get("file") else split_sections(text, always=asked.get("make") == "map")
    n.body = intro
    for i, (title, body) in enumerate(parts):
        n.parts.append(Node(f"{n.key}#{i}", title, body, n.ask_id, n.answer_id, title, above=n))


def _open_live(n: Node, live: dict):
    n.state = "run"
    cards = [s for s in live["steps"] if s.get("section")] if live.get("make") == "map" else []
    if cards and not live["text"]:
        n.state = "run" if any(s["state"] in ("run", "wait") for s in cards) else ""
        n.meta["busy_parts"] = True
        for i, s in enumerate(cards):
            state = {"done": "", "fail": "fail"}.get(s["state"], s["state"])
            n.parts.append(Node(f"{n.key}#{i}", s["section"], s["text"], n.ask_id, 0, s["section"], state=state, above=n))
        return
    n.body, parts = split_sections(live["text"], always=live.get("make") == "map")
    for i, (title, body) in enumerate(parts):
        n.parts.append(Node(f"{n.key}#{i}", title, body, n.ask_id, 0, title, above=n,
                            state="run" if i == len(parts) - 1 else ""))


def arrange(roots: list[Node], folded: set[str] = frozenset()) -> list[Node]:
    """Give every visible card a column and a height above the ground. Needs `h` to be set.
    Returns the visible cards."""
    free: dict[int, float] = {}
    seen: list[Node] = []

    def room(cols) -> float:
        return max((free.get(c, 0.0) for c in cols), default=0.0)

    def put(n: Node, col: int, y: float):
        n.col, n.y = col, max(y, free.get(col, 0.0))
        free[col] = n.y + n.h + GAP_Y
        seen.append(n)
        n.folded = n.key in folded and bool(n.grown())
        if n.folded:
            return
        wide = 0
        if n.parts:
            wide = 1 if len(n.parts) <= 2 else 2 if len(n.parts) <= 6 else 3
            cols = range(col + 1, col + 1 + wide)
            top = max(n.y, room(cols))
            for c in cols:
                free[c] = top
            for p in n.parts:                       # always into the shortest column
                c = min(cols, key=lambda c: (round(free[c]), c))
                p.col, p.y = c, free[c]
                free[c] += p.h + GAP_Y
                p.folded = p.key in folded and bool(p.sides)
                seen.append(p)
            for p in n.parts:
                if not p.folded:
                    for s in p.sides:
                        put(s, col + 1 + wide, p.y)
        for s in n.sides:
            put(s, col + 1 + wide, n.y)
        if n.flow:
            put(n.flow, col, n.y + n.h + GAP_Y)

    for r in roots:
        # a new question on the same map starts below everything that is there
        put(r, 0, room(free) + (GAP_Y if free else 0))
    return seen
