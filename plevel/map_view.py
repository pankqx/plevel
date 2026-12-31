"""The map: a whole subject on one canvas, as cards joined by stems.

Zoomed in, a card shows its text. Zoomed out, it shows only its headline, in letters that stay
readable, so forty cards can be taken in at a glance. Click a card and your next question grows
from it; the model then sees only the path that leads there, not the whole map.

Everything can be arranged: cards moved, resized, named, coloured and connected, notes written on
the ground. `Arrangement` holds all of that; this file turns hands on the canvas into changes to it.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QMenu, QWidgetAction

from . import motion, theme
from .arrangement import Arrangement, paint_all
from .art import grain
from .controls import IconButton
from .map_cards import NEAR, PAD, TITLE_Y, Card, Link, MapName, Stem
from .map_tools import Editor, LookPanel, Swatches
from .progress import Progress, left_text
from .scenes import LOOP
from .tree import CARD_W, GAP_Y, Node, arrange, build
from .work_view import now_doing

ZOOM_MIN, ZOOM_MAX = 0.12, 1.8


class MapView(QGraphicsView):
    picked = Signal(object)             # Node, or None for the empty ground
    opened = Signal(object)             # Node: read it in the thread
    copy_requested = Signal(object)
    save_requested = Signal(object, str)
    delete_requested = Signal(object)
    missing = Signal(str)               # a file that is not there any more
    arranged = Signal()                 # something was moved, coloured, named, ...: worth saving
    restyled = Signal()                 # shape, colours or ground of the whole map: also for the next new map
    named = Signal(str)                 # a name for the whole map
    said = Signal(str)                  # one line for the status bar

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("map")
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.NoAnchor)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.setAcceptDrops(False)              # the window takes dropped files
        self.board = QGraphicsScene(self)
        self.setScene(self.board)
        self.cards: dict[str, Card] = {}
        self.stems: dict[str, Stem] = {}
        self.nodes: dict[str, Node] = {}
        self.order: list[Node] = []
        self.selected = ""
        self.state = Arrangement()
        self.many: set[str] = set()             # cards chosen together, to move or colour them at once
        self.joining = ""                       # the card a new connection starts from
        self.links: dict[tuple[str, str], Link] = {}
        self.name = MapName(self)
        self.name.setVisible(False)
        self.board.addItem(self.name)
        self.editor: Editor | None = None
        self.guides: list[tuple[QPointF, QPointF]] = []         # where a dragged card lines up with another
        self.loose: dict[Card, float] = {}      # cards that are being pulled along, and how eagerly they follow
        self._held: dict | None = None
        self._band: tuple[QPointF, QPointF] | None = None
        self._rows: list[dict] = []
        self._make_room = False                 # the shape changed: notes may stand in the way
        self._laid: set[str] = set()            # notes that somebody put on top of a card
        self.progress: Progress | None = None
        self.percent, self.left = 0.0, ""
        self.live: dict | None = None
        self.zoom = 1.0
        self._pan: QPoint | None = None
        self._auto = True                       # the camera follows new cards until you move it yourself
        self._eye = QPointF(0, 0)               # the scene point in the middle of the window
        self._cam = motion.Glide(self, 1.0, 420, QEasingCurve.InOutCubic, changed=self._camera)
        self._cam_from = self._cam_to = (0.0, 0.0, 1.0)

        self.bar = QFrame(self.viewport())
        self.bar.setObjectName("cardtools")
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(4, 3, 4, 3)
        row.setSpacing(0)
        for icon, tip, fn in (("sticky-note", "Write a note on the map (or double-click the ground)", self.write_note),
                              ("palette", "Shape, colours and ground of this map", self._open_look),
                              ("minus", "Smaller (Ctrl+scroll)", lambda: self.zoom_by(1 / 1.25)),
                              ("", "", None),
                              ("plus", "Bigger (Ctrl+scroll)", lambda: self.zoom_by(1.25)),
                              ("scan", "See the whole map (F)", self.fit)):
            if not icon:
                self.zoom_label = QLabel("100%")
                self.zoom_label.setObjectName("tiny")
                self.zoom_label.setAlignment(Qt.AlignCenter)
                self.zoom_label.setFixedWidth(40)
                row.addWidget(self.zoom_label)
                continue
            b = IconButton(icon, tip, size=30, on="SURFACE")
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
            if icon == "palette":
                self.look_btn = b
                row.addSpacing(8)
        self._clock = QTimer(self)
        self._clock.setInterval(40)
        self._clock.timeout.connect(self._tick)
        self._wind = QTimer(self)               # runs only while cards follow a dragged one
        self._wind.setInterval(16)
        self._wind.timeout.connect(self._follow_hand)

    # ---- content ------------------------------------------------------
    def show_tree(self, rows: list[dict], selected: str = "", live: dict | None = None, fresh: bool = False):
        """Bring the canvas in line with the chat. `fresh` means another chat was opened."""
        if fresh:
            if self.editor:
                self.editor.finish(keep=False)
            for it in (*self.cards.values(), *self.stems.values(), *self.links.values()):
                self.board.removeItem(it)
            self.cards.clear()
            self.stems.clear()
            self.links.clear()
            self.loose.clear()
            self.many, self.joining = set(), ""
        elif live and not self.live:                # what lies on something now was put there on purpose
            self._laid = self._covered()
        answered = bool(self.live and not live and not fresh)
        self.live, self._rows = live, rows
        roots, notes = self._with_notes(build(rows, live))
        paint_all(roots + notes, self.state)
        self.nodes = {n.key: n for r in roots + notes for n in (r, *r.everything())}
        if selected != self.selected:
            self.selected = selected
        new = []
        for key, n in self.nodes.items():
            card = self.cards.get(key)
            if card is None:
                card = Card(self, n)
                card.setZValue(1)
                self.cards[key] = card
                self.board.addItem(card)
                new.append(card)
            card.set_node(n)
            n.h = card.h
        self.order = arrange(roots, self.state.folded, self.state.shape)
        stepped = False
        for n in notes:                             # a note stands where somebody put it, with what grew from it around it
            own, at = arrange([n], self.state.folded, self.state.shape), self.state.note(n.key)
            by = (at["x"] - n.x, at["y"] - n.y)
            for c in own:
                c.x, c.y = c.x + by[0], c.y + by[1]
            if self._make_room or (answered and n.key not in self._laid):
                stepped |= self._step_aside(n, own)
            self.order += own
        self._make_room = False
        shown = {n.key for n in self.order}
        for key in [k for k in self.cards if k not in self.nodes]:
            self.board.removeItem(self.cards.pop(key))
        for key in [k for k in self.stems if k not in shown or not self.nodes[k].above]:
            self.board.removeItem(self.stems.pop(key))
        pairs = {(a, b) for a, b in self.state.links if a in shown and b in shown}
        for pair in set(self.links) - pairs:
            self.board.removeItem(self.links.pop(pair))
        for key, card in self.cards.items():
            card.setVisible(key in shown)
        for n in self.order:
            card = self.cards[n.key]
            card.go_to(self._spot(n), fresh or card in new)
        path = self.path_keys()
        for n in self.order:
            if n.above is None:
                continue
            stem = self.stems.get(n.key)
            if stem is None:
                stem = self.stems[n.key] = Stem(self)
                self.board.addItem(stem)
                if not fresh:
                    stem.grow = 0.0
                    g = motion.Glide(self, 0.0, 420, changed=lambda: None)
                    g._changed = lambda g=g, s=stem: (setattr(s, "grow", g.value), s.update())
                    g.to(1.0)
            stem.on_path, stem.ink = n.key in path, n.ink
            self._draw_stem(n)
        for pair in pairs - set(self.links):
            self.links[pair] = Link(self, *pair)
            self.board.addItem(self.links[pair])
        for link in self.links.values():
            link.follow()
        self._place_name()
        for card in new:
            if not fresh:
                card.appear.jump(0.0)
                card.appear.to(1.0)
        self._resize_ground()
        if stepped:
            self.arranged.emit()
        if fresh:
            self._auto = True
            self.frame(True)
        elif self._auto and (new or live):
            self.frame()
        if live and not self._clock.isActive():
            self._clock.start()
        elif not live:
            self._clock.stop()
        self.viewport().update()

    def relayout(self):
        """The arrangement changed, the chat did not."""
        self.show_tree(self._rows, self.selected, self.live)

    def _with_notes(self, stems: list[Node]) -> tuple[list[Node], list[Node]]:
        """Turn the saved notes into cards, and hang the questions about a note on it."""
        notes = {n["key"]: Node(n["key"], "", n["text"], meta={"note": True}) for n in self.state.notes}
        roots = []
        for r in stems:
            note = notes.get(r.meta.get("ask", {}).get("note"))
            if note:
                r.above = note
                note.sides.append(r)
            else:
                roots.append(r)
        return roots, list(notes.values())

    def _covered(self) -> set[str]:
        """The notes that lie on another card."""
        at = {k: QRectF(c._to, c._to + QPointF(c.w, c.h)) for k, c in self.cards.items() if c.isVisible()}
        return {n["key"] for n in self.state.notes if n["key"] in at and
                any(k != n["key"] and at[n["key"]].intersects(box) for k, box in at.items())}

    def _step_aside(self, note: Node, own: list[Node]) -> bool:
        """Cards came to stand where a note is: the note, with what grew from it, looks for the nearest free place."""
        def box(n: Node) -> QRectF:
            at = self._spot(n)
            return QRectF(at, at + QPointF(n.w, n.h)).adjusted(-10, -10, 10, 10)
        others, mine = [box(n) for n in self.order], [box(n) for n in own]
        for i in range(400):                        # in wider and wider rings
            turn, far = i * 2.4, 26 * math.sqrt(i)
            by = QPointF(math.cos(turn) * far * 1.5, math.sin(turn) * far)
            if not any(m.translated(by).intersects(o) for m in mine for o in others):
                if i:
                    at = self.state.note(note.key)
                    at["x"], at["y"] = round(at["x"] + by.x(), 1), round(at["y"] + by.y(), 1)
                    for c in own:
                        c.x, c.y = c.x + by.x(), c.y + by.y()
                return i > 0
        return False

    def _spot(self, n: Node) -> QPointF:
        """Where a card belongs, moved by how far it or anything before it was dragged."""
        x, y, up, moved = n.x, n.y, n, self.state.offsets
        while up:
            d = moved.get(up.key)
            if d:
                x, y = x + d[0], y + d[1]
            up = up.above
        return QPointF(x, y)

    def set_name(self, text: str, show: bool):
        self.name.set_text(text)
        self.name.setVisible(show and bool(text))
        self._place_name()

    def _place_name(self):
        r = self._cards_rect()
        self.name.setPos(r.left(), r.top() - MapName.H - 16)

    def path_keys(self) -> set[str]:
        """The selected card and everything it grew from: what the model will see."""
        out, n = set(), self.nodes.get(self.selected)
        while n:
            out.add(n.key)
            n = n.above
        return out

    # ---- stems --------------------------------------------------------
    def follow_stems(self, card: Card):
        n = card.node
        if n.key in self.stems:
            self._draw_stem(n)
        for c in (*n.grown(), *(n.above.parts if n.section and n.above else ())):       # parts hang on each other
            if c.key in self.stems:
                self._draw_stem(c)
        for link in self.links.values():
            if n.key in (link.a, link.b):
                link.follow()

    def _hung_on(self, n: Node) -> Card | None:
        """The part above this one, as long as this one still stands below it."""
        same = [p for p in n.above.parts if p.col == n.col] if n.section else []
        i = same.index(n) if n in same else 0
        up, me = self.cards.get(same[i - 1].key) if i else None, self.cards.get(n.key)
        if up and me and up.pos().y() + up.h < me.pos().y() and abs(up.pos().x() - me.pos().x()) < up.w * 0.7:
            return up
        return None

    def _draw_stem(self, n: Node):
        a, b = self.cards.get(n.above.key), self.cards.get(n.key)
        stem = self.stems.get(n.key)
        if not a or not b or not stem:
            return
        leaf = None
        start, end, shape = a.pos(), b.pos(), self.state.shape
        hung = self._hung_on(n)
        if shape == "tree":                         # from the middle of the lower edge to the middle of the upper one
            path = _bend(start + QPointF(a.w / 2, a.h), end + QPointF(b.w / 2, 0), across=False)
        elif shape == "sides":                      # out of the side that looks at the other card
            s = 1 if end.x() + b.w / 2 >= start.x() + a.w / 2 else 0
            path = _bend(start + QPointF(a.w * s, a.h / 2), end + QPointF(b.w * (1 - s), b.h / 2), across=True)
        elif n.above.flow is n:                     # straight down
            path = _bend(start + QPointF(34, a.h), end + QPointF(34, 0), across=False)
        elif hung:                                  # a part under another part: down from that one
            path = _bend(hung.pos() + QPointF(34, hung.h), end + QPointF(34, 0), across=False)
        else:                                       # out to the right
            path = _bend(start + QPointF(a.w, 25), end + QPointF(0, 25), across=True)
            if not n.section:                       # a side question puts out a leaf where it leaves the card
                leaf = (path.pointAtPercent(path.percentAtLength(15)), -42)
        stem.set_line(path, leaf)

    # ---- camera -------------------------------------------------------
    def _resize_ground(self):
        """Room to look past the outermost cards."""
        r = self.content_rect()
        w, h = self.viewport().width() / ZOOM_MIN, self.viewport().height() / ZOOM_MIN
        self.board.setSceneRect(r.adjusted(-w, -h, w, h))

    def _cards_rect(self) -> QRectF:
        r = QRectF()
        for n in self.order:
            c = self.cards[n.key]
            r = r.united(QRectF(c._to, c._to + QPointF(c.w, c.h)))
        return r if not r.isNull() else QRectF(0, 0, CARD_W, 200)

    def content_rect(self) -> QRectF:
        r = self._cards_rect()
        return r.united(self.name.mapRectToScene(self.name.boundingRect())) if self.name.isVisible() else r

    def _look(self, x: float, y: float, z: float):
        self.zoom, self._eye = z, QPointF(x, y)
        self.resetTransform()
        self.scale(z, z)
        self.centerOn(self._eye)
        self.zoom_label.setText(f"{round(z * 100)}%")

    def _camera(self):
        k = self._cam.value
        self._look(*(a + (b - a) * k for a, b in zip(self._cam_from, self._cam_to)))

    def fly(self, x: float, y: float, z: float, at_once: bool = False):
        z = max(ZOOM_MIN, min(ZOOM_MAX, z))
        self._cam_from, self._cam_to = (self._eye.x(), self._eye.y(), self.zoom), (x, y, z)
        if at_once or not self.isVisible():
            self._cam.jump(1.0)
            return
        self._cam.jump(0.0)
        self._cam.to(1.0)

    def fit(self):
        """The whole map in one look, and no card behind the buttons in the corner."""
        self._auto = True
        self._show_rect(self.content_rect(), 1.0, ZOOM_MIN)
        x, y, z = self._cam_to
        bar = QRectF(self.bar.geometry()).translated(-self.viewport().width() / 2, -self.viewport().height() / 2)
        bar = QRectF(bar.topLeft() / z, bar.size() / z).translated(x, y)
        if any(QRectF(self.cards[n.key]._to, self.cards[n.key]._to + QPointF(n.w, n.h)).intersects(bar) for n in self.order):
            self._show_rect(self.content_rect(), 1.0, ZOOM_MIN, foot=self.bar.height() + 4)

    def frame(self, at_once: bool = False):
        """Let the camera find a good view: the whole map if it fits at reading size, otherwise the
        card you are at with everything beside it."""
        if not self._auto or not self.order:
            return
        everything = self.content_rect()
        vw, vh = self.viewport().width(), self.viewport().height()
        if everything.width() * 0.8 <= vw - 48 and everything.height() * 0.8 <= vh - 48:
            self._show_rect(everything, 1.0, 0.8, at_once)
            return
        card = self.cards.get(self.selected) or self.cards[self.order[-1].key]
        n = card.node.above if card.part else card.node
        r = QRectF()
        for key in [n.key, *(p.key for p in n.parts), card.node.key]:
            if key in self.cards:
                c = self.cards[key]
                r = r.united(QRectF(c._to, c._to + QPointF(c.w, c.h)))
        self._show_rect(r, 1.0, 0.76 if n.parts else 1.0, at_once)

    def _show_rect(self, r: QRectF, most: float, least: float, at_once: bool = False, foot: int = 0):
        vw, vh = max(self.viewport().width(), 200), max(self.viewport().height() - foot, 150)
        z = max(least, min(most, (vw - 48) / r.width(), (vh - 48) / r.height()))
        x, y = r.center().x(), r.center().y()
        if r.width() * z > vw - 40:                         # too much: start at its top left corner
            x = r.left() + (vw / 2 - 24) / z
        if r.height() * z > vh - 40:
            y = r.top() + (vh / 2 - 24) / z
        y += foot / 2 / z
        a, b, c = self._cam_to
        if at_once or abs(a - x) * z > 3 or abs(b - y) * z > 3 or abs(c - z) > 0.01:
            self.fly(x, y, z, at_once)

    def bring(self, key: str):
        """Move just enough to make one card visible."""
        card = self.cards.get(key)
        if not card:
            return
        vw, vh, z = self.viewport().width(), self.viewport().height(), self.zoom
        r = QRectF(card._to, card._to + QPointF(card.w, card.h)).adjusted(-24, -24, 24, 24)
        x, y = self._cam_to[0], self._cam_to[1]
        x = min(max(x, r.right() - vw / z / 2), r.left() + vw / z / 2)
        y = min(max(y, r.bottom() - vh / z / 2), r.top() + vh / z / 2)
        if (x, y) != self._cam_to[:2]:
            self.fly(x, y, z)

    def zoom_by(self, factor: float, at: QPointF | None = None):
        self._auto = False
        z = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * factor))
        if at is None:
            self.fly(self._eye.x(), self._eye.y(), z)
            return
        # the point under the pointer stays under the pointer
        mid = QPointF(self.viewport().width() / 2, self.viewport().height() / 2)
        there = self._eye + (at - mid) / self.zoom
        eye = there - (at - mid) / z
        self._cam.jump(1.0)
        self._look(eye.x(), eye.y(), z)
        self._cam_to = (eye.x(), eye.y(), z)

    def pan_by(self, dx: float, dy: float):
        self._auto = False
        self._cam._anim.stop()
        r = self.content_rect()
        x = max(r.left() - 200, min(r.right() + 200, self._eye.x() - dx / self.zoom))
        y = max(r.top() - 200, min(r.bottom() + 200, self._eye.y() - dy / self.zoom))
        self._look(x, y, self.zoom)
        self._cam_to = (x, y, self.zoom)

    # ---- live ---------------------------------------------------------
    def _tick(self):
        """Runs only while an answer is being written."""
        if not self.live or not self.isVisible():
            return
        if self.progress:
            self.percent, self.left = self.progress.percent(), left_text(self.progress.seconds_left())
        steps = self.live["steps"]
        for card in self.cards.values():
            n = card.node
            if n.state != "run":
                continue
            if card.part:
                kind = "write" if n.body else "think"
            else:
                kind = now_doing(steps, self.live["text"], self.live.get("waking", ""))[0]
            if kind != card.scene_kind:
                card.scene_kind, card.scene_t = kind, 0.0
            card.scene_t = 0.55 if motion.reduced() else (card.scene_t + 0.04 / LOOP.get(kind, 4.0)) % 1.0
            card.update()

    # ---- choosing -----------------------------------------------------
    def pick(self, key: str):
        self.selected, self.many = key, set()
        self.setFocus()
        self.picked.emit(self.nodes.get(key))
        self._mark_path()

    def toggle(self, key: str):
        """Ctrl+click: choose several cards."""
        if not self.many and self.selected and self.selected != key:
            self.many = {self.selected}
        self.many ^= {key}
        self._say_many()
        self.viewport().update()

    def _say_many(self):
        if len(self.many) > 1:
            self.said.emit(f"{len(self.many)} cards chosen: drag, resize or colour them together")

    def _chosen(self, key: str) -> list[str]:
        """What a change to this card is meant for: it alone, or all that are chosen with it."""
        return sorted(self.many) if key in self.many else [key]

    def _mark_path(self):
        path = self.path_keys()
        for key, stem in self.stems.items():
            stem.on_path = key in path
            stem.update()
        self.viewport().update()

    def cancel(self) -> bool:
        """Esc: leave whatever was begun. False if there was nothing."""
        if self.joining:
            self.joining = ""
            self.viewport().unsetCursor()
            self.said.emit("")
        elif self.many:
            self.many = set()
        else:
            return False
        self.viewport().update()
        return True

    # ---- moving -------------------------------------------------------
    def grab_cards(self, card: Card, alone: bool):
        """A card is about to be dragged. What grew from it comes along, unless Alt is held (`alone`)."""
        self.state.remember()
        keys = set(self._chosen(card.node.key))

        def led(n: Node) -> bool:                   # moves already because something before it does
            up = n.above
            while up and up.key not in keys:
                up = up.above
            return up is not None
        heads = [self.nodes[k] for k in keys if k in self.nodes]
        if not alone:
            heads = [n for n in heads if not led(n)]
        self._held = {"lead": card, "from": QPointF(card._to), "heads": heads, "alone": alone}
        for n in heads:
            self.cards[n.key].setZValue(3)

    def drag(self, by: QPointF):
        h = self._held
        if not h:
            return
        want = self._line_up(h["from"] + by, h)
        step = want - h["lead"]._to
        for n in h["heads"]:
            self._shift(n, step.x(), step.y())
            if h["alone"]:
                for c in n.grown():
                    self._shift(c, -step.x(), -step.y())
        near = {n.key for n in h["heads"]}
        calm = motion.reduced() or not motion.on_screen(self)
        for n in h["heads"]:
            todo = [(n, 0)]
            while todo:                             # the further from the hand, the later a card follows
                c, depth = todo.pop()
                card, spot = self.cards.get(c.key), self._spot(c)
                if card and spot != card._to:
                    now = c.key in near or calm
                    card.aim(spot, now)
                    if not now:
                        self.loose[card] = max(0.1, 0.34 - 0.06 * depth)
                todo += [(g, depth + 1) for g in c.grown()]
        if self.loose and not self._wind.isActive():
            self._wind.start()
        self._place_name()
        self.viewport().update()

    def _shift(self, n: Node, dx: float, dy: float):
        if n.meta.get("note"):
            at = self.state.note(n.key)
            at["x"], at["y"] = at["x"] + dx, at["y"] + dy
            for c in (n, *n.everything()):
                c.x, c.y = c.x + dx, c.y + dy
        else:
            d = self.state.offsets.setdefault(n.key, [0.0, 0.0])
            d[0] += dx
            d[1] += dy

    def _line_up(self, want: QPointF, h: dict) -> QPointF:
        """Close to the edge of another card, snap to it and show the line."""
        lead, self.guides = h["lead"], []
        moving = {k for n in h["heads"] for k in (n.key, *(c.key for c in n.everything()))}
        view = self.mapToScene(self.viewport().rect()).boundingRect()
        best = {"x": (8 / self.zoom, 0.0, None), "y": (8 / self.zoom, 0.0, None)}
        for n in self.order:
            c = self.cards[n.key]
            if n.key in moving or not view.intersects(QRectF(c._to, c._to + QPointF(c.w, c.h))):
                continue
            x, y = c._to.x(), c._to.y()
            for mine, theirs in ((want.x(), x), (want.x() + lead.w, x + c.w), (want.x() + lead.w / 2, x + c.w / 2)):
                if abs(theirs - mine) < best["x"][0]:
                    best["x"] = (abs(theirs - mine), theirs - mine, (theirs, c))
            for mine, theirs in ((want.y(), y), (want.y() + lead.h, y + c.h), (want.y(), y + c.h + GAP_Y)):
                if abs(theirs - mine) < best["y"][0]:
                    best["y"] = (abs(theirs - mine), theirs - mine, (theirs, c))
        out = want + QPointF(best["x"][1], best["y"][1])
        if best["x"][2]:
            at, c = best["x"][2]
            self.guides.append((QPointF(at, min(out.y(), c._to.y()) - 12), QPointF(at, max(out.y() + lead.h, c._to.y() + c.h) + 12)))
        if best["y"][2]:
            at, c = best["y"][2]
            self.guides.append((QPointF(min(out.x(), c._to.x()) - 12, at), QPointF(max(out.x() + lead.w, c._to.x() + c.w) + 12, at)))
        return out

    def _follow_hand(self):
        """Pull the branch along behind the card that is dragged. Ends when everything has arrived."""
        for card, pull in list(self.loose.items()):
            d = card._to - card.pos()
            if abs(d.x()) + abs(d.y()) < 0.8 or not self.isVisible():
                card.setPos(card._to)
                self.loose.pop(card, None)
            else:
                card.setPos(card.pos() + d * pull)
            self.follow_stems(card)
        if not self.loose:
            self._wind.stop()

    def dropped(self):
        if self._held:
            for n in self._held["heads"]:
                self.cards[n.key].setZValue(1)
        self._held, self.guides = None, []
        self._resize_ground()
        self.arranged.emit()

    def fold(self, key: str):
        self.state.remember()
        self.state.folded ^= {key}
        self.arranged.emit()

    def tidy(self):
        self.state.remember()
        self.state.offsets.clear()
        self._auto = True
        self.arranged.emit()
        self.frame()

    # ---- size, colour, names ------------------------------------------
    def resize_cards(self, card: Card, w: float, h: float):
        for k in self._chosen(card.node.key):
            self.state.size(k, w, h)
        self.relayout()

    def usual_size(self, key: str):
        self.state.remember()
        for k in self._chosen(key):
            self.state.look(k, w=None, h=None)
        self.arranged.emit()

    def colour(self, key: str, ink: str, deep: bool):
        self.state.remember()
        for k in self._chosen(key):
            self.state.look(k, ink=ink, deep=deep)
            if deep and k in self.nodes:            # one colour for the whole branch, also where others were chosen before
                for c in self.nodes[k].everything():
                    self.state.look(c.key, ink=None, deep=None)
        self.arranged.emit()

    def ink_menu(self, node: Node, parent: QMenu | None = None) -> QMenu:
        """The colour picker. It stays open, so a colour can be tried on."""
        m = QMenu("Colour", parent or self)
        m.setAttribute(Qt.WA_DeleteOnClose, parent is None)
        mine = self.state.looks.get(node.key, {})
        row = Swatches(node.ink or "plain")
        act = QWidgetAction(m)
        act.setDefaultWidget(row)
        m.addAction(act)
        whole = m.addAction("Colour everything that grew from it too")
        whole.setCheckable(True)
        whole.setChecked(bool(mine.get("deep", bool(node.grown()))))
        whole.setVisible(bool(node.grown()) or len(self._chosen(node.key)) > 1)
        row.chosen.connect(lambda ink: self.colour(node.key, ink, whole.isChecked() and whole.isVisible()))
        whole.toggled.connect(lambda on: self.colour(node.key, row.current, on))
        return m

    def _write(self, text: str, box: QRectF, px: float, lines: bool, fill: str, hint: str, done):
        """Open the box for writing at a place on the map."""
        if self.editor:
            self.editor.finish()
        self.setFocus()
        view = QRectF(self.mapFromScene(box.topLeft()), self.mapFromScene(box.bottomRight()))
        view.setWidth(max(view.width(), 160))
        self.editor = e = Editor(self.viewport(), text, view, max(12.0, px * self.zoom), 400 if lines else 700, lines, fill, hint)

        def written(new):
            if self.editor is e:
                self.editor = None
            done(new)
            self.viewport().update()
        e.written.connect(written)

    def _come_close(self, key: str):
        """Writing needs letters of a readable size, and the card on the screen."""
        c = self.cards[key]
        self._auto = False
        view = self.mapToScene(self.viewport().rect()).boundingRect().adjusted(8, 8, -8, -60)
        if self.zoom < NEAR or not view.contains(QRectF(c._to, c._to + QPointF(c.w, min(c.h, 110)))):
            self.fly(c._to.x() + c.w / 2, c._to.y() + min(c.h, 300) / 2, max(self.zoom, 1.0), at_once=True)

    def edit_name(self, key: str):
        n = self.nodes.get(key)
        if not n or n.state:
            return
        self._come_close(key)
        c = self.cards[key]
        box = QRectF(c._to + QPointF(PAD - 8, TITLE_Y - 7), c._to + QPointF(c.w - PAD + 8, TITLE_Y + c.title_h + 4))

        def done(new):
            if new is None or new == n.title:
                return
            self.state.remember()
            self.state.look(key, name=new)              # an empty name brings the question back
            self.arranged.emit()
        self._write(n.title, box, 15 if c.part else 17, False, theme.ink(n.ink)[0], "Name of this card", done)

    def edit_map_name(self):
        """Give the whole map a name, right on the ground above it."""
        self._auto = False
        if not self.name.isVisible():
            self._place_name()
        at = self.name.pos()
        if self.zoom < 0.6 or not self.mapToScene(self.viewport().rect()).boundingRect().contains(at):
            z = max(self.zoom, 0.6)
            self.fly(at.x() + self.viewport().width() / 2 / z - 40, at.y() + self.viewport().height() / 2 / z - 40, z, at_once=True)
        box = QRectF(at.x() - 8, at.y(), max(self.name.wide + 90, 460), MapName.H)
        self._write(self.name.text, box, MapName.PX * 0.92, False, theme.BG, "Name of this map", lambda new: new and self.named.emit(new))

    # ---- notes --------------------------------------------------------
    def write_note(self, at: QPointF | None = None):
        """A new note, at a point of the map or at the first free place near the middle."""
        if self.live:
            return
        self._auto = False
        if self.zoom < NEAR:
            here = at or self._eye
            self.fly(here.x(), here.y(), 1.0, at_once=True)
        if at is None:
            at = self._eye - QPointF(120, 60)
            taken = [QRectF(c._to, c._to + QPointF(c.w, c.h)).adjusted(-16, -16, 16, 16) for c in self.cards.values() if c.isVisible()]
            for i in range(60):                     # in wider and wider rings
                turn, far = i * 2.4, 34 * math.sqrt(i) * 1.6
                spot = at + QPointF(math.cos(turn) * far * 1.5, math.sin(turn) * far)
                if not any(t.intersects(QRectF(spot, spot + QPointF(240, 110))) for t in taken):
                    at = spot
                    break
        self.state.remember()
        key = self.state.add_note("", at.x(), at.y())
        self.relayout()
        self.edit_note(key)

    def edit_note(self, key: str):
        note = self.state.note(key)
        if not note or key not in self.cards:
            return
        self._come_close(key)
        self.selected = key
        self.picked.emit(self.nodes.get(key))
        c, before = self.cards[key], note["text"]

        def done(new):
            now = self.state.note(key)
            if not now or new is None:
                return
            if before and new != before:
                self.state.remember()
                now = self.state.note(key)
            if new:
                now["text"] = new
            else:
                self.state.forget([key])
            self.arranged.emit()
        box = QRectF(c._to, c._to + QPointF(c.w, max(c.h, 96)))
        self._write(before, box, 14, True, theme.ink(self.nodes[key].ink)[0], "Your own words", done)

    def drop_note(self, key: str):
        self.state.remember()
        self.state.forget([key])
        self.selected = "" if self.selected == key else self.selected
        self.picked.emit(None)
        self.arranged.emit()
        self.said.emit("Note removed. Ctrl+Z brings it back.")

    # ---- connections --------------------------------------------------
    def start_link(self, key: str):
        self.joining = key
        self._pointer = self.cards[key]._to + QPointF(self.cards[key].w, 25)
        self.viewport().setMouseTracking(True)
        self.viewport().setCursor(QCursor(Qt.CrossCursor))
        self.said.emit("Click the card to connect it with. Esc leaves it.")
        self.viewport().update()

    def join(self, key: str):
        a, self.joining = self.joining, ""
        self.viewport().unsetCursor()
        if a == key or a not in self.nodes:
            self.said.emit("")
            self.viewport().update()
            return
        self.state.remember()
        made = self.state.link(a, key)
        self.arranged.emit()
        self.said.emit("Connected. A question from one of them now also sees the other." if made else "Connection removed")

    def title(self, key: str) -> str:
        """What to call a card in a sentence."""
        n = self.nodes.get(key)
        text = (n.title or " ".join(re.sub(r"[*_`#>]+", "", n.body).split())) if n else ""
        return text if len(text) <= 44 else text[:43].rstrip() + "…"

    def link_menu(self, a: str, b: str, at: QPoint):
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        m.addAction("Remove this connection", lambda: self._unlink(a, b))
        m.popup(at)

    def _unlink(self, a: str, b: str):
        self.state.remember()
        if b in self.state.linked(a):
            self.state.link(a, b)
        self.arranged.emit()

    # ---- the whole map ------------------------------------------------
    def undo(self):
        self._time_travel(self.state.undo, "There is nothing to take back on this map")

    def redo(self):
        self._time_travel(self.state.redo, "There is nothing to repeat")

    def _time_travel(self, go, nothing: str):
        if self.editor or self._held:
            return
        if go():
            self.arranged.emit()
            self.restyled.emit()
        else:
            self.said.emit(nothing)

    def restyle(self, what: str, choice: str):
        self.state.remember()
        setattr(self.state, what, choice)
        self._make_room = what == "shape"
        self.arranged.emit()
        self.restyled.emit()
        if what == "shape":
            self.fit()

    def _open_look(self):
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        panel = LookPanel(self.state)
        panel.changed.connect(self.restyle)

        def asked(key):
            {"undo": self.undo, "tidy": self.tidy}[key]()
            for k, row in panel.rows.items():
                row.set_value(getattr(self.state, k))
        panel.asked.connect(asked)
        act = QWidgetAction(m)
        act.setDefaultWidget(panel)
        m.addAction(act)
        size = m.sizeHint()
        m.popup(self.look_btn.mapToGlobal(QPoint(0, 0)) - QPoint(size.width() // 2, size.height() + 10))

    def ground_menu(self, at: QPoint, scene: QPointF):
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        m.addAction("Write a note here", lambda: self.write_note(scene))
        m.addAction("Name this map", self.edit_map_name)
        m.addSeparator()
        for key, title, options in LookPanel.ROWS:
            sub = m.addMenu(title)
            for value, label, _ in options:
                a = sub.addAction(label, lambda k=key, v=value: self.restyle(k, v))
                a.setCheckable(True)
                a.setChecked(getattr(self.state, key) == value)
        m.addSeparator()
        m.addAction("Undo\tCtrl+Z", self.undo)
        m.addAction("Redo\tCtrl+Shift+Z", self.redo)
        if self.state.offsets:
            m.addAction("Tidy up the map", self.tidy)
        m.addAction("See the whole map\tF", self.fit)
        m.popup(at)

    def menu(self, node: Node, at: QPoint):
        key, note = node.key, bool(node.meta.get("note"))
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        if note:
            m.addAction("Write", lambda: self.edit_note(key))
        else:
            m.addAction("Read it at full size", lambda: self.opened.emit(node))
        m.addAction("Give it a name", lambda: self.edit_name(key)).setVisible(not note)
        m.addMenu(self.ink_menu(node, m))
        if {"w", "h"} & set(self.state.looks.get(key, {})):
            m.addAction("Usual size", lambda: self.usual_size(key))
        m.addAction("Connect with another card", lambda: self.start_link(key))
        for other in self.state.linked(key):
            m.addAction(f"Remove the connection with “{self.title(other)}”", lambda o=other: self._unlink(key, o))
        m.addSeparator()
        m.addAction("Copy", lambda: self.copy_requested.emit(node))
        if path := self.cards[key].file():
            m.addAction("Open the file", lambda: self.open_file(path))
            m.addAction("Show it in its folder", lambda: self.open_file(path.parent))
        if node.answer_id:
            save = m.addMenu("Save as")
            for kind, label in (("word", "Word document (.docx)"), ("slides", "Presentation (.pptx)"), ("pdf", "PDF"),
                                ("markdown", "Markdown (.md)")):
                save.addAction(label, lambda k=kind: self.save_requested.emit(node, k))
        if node.grown():
            m.addAction("Unfold" if node.folded else "Fold what grew from it", lambda: self.fold(key))
        if note:
            m.addSeparator()
            m.addAction("Remove this note\tDel", lambda: self.drop_note(key))
        elif not node.section:
            m.addSeparator()
            m.addAction("Delete this card\tDel", lambda: self.delete_requested.emit(node))
        m.popup(at)

    def open_file(self, path: Path):
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self.missing.emit(path.name)

    def _place_bar(self):
        self.bar.adjustSize()
        self.bar.move(self.viewport().width() - self.bar.width() - 16, self.viewport().height() - self.bar.height() - 10)

    # ---- events -------------------------------------------------------
    def wheelEvent(self, e):
        if self.editor:
            self.editor.finish()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom_by(math.pow(1.0016, e.angleDelta().y()), e.position())
        else:
            d = e.pixelDelta() if not e.pixelDelta().isNull() else e.angleDelta() * 0.6
            dx, dy = d.x(), d.y()
            if e.modifiers() & Qt.ShiftModifier and not dx:
                dx, dy = dy, 0
            self.pan_by(dx, dy)
        e.accept()

    def viewportEvent(self, e):
        if e.type() == QEvent.NativeGesture and e.gestureType() == Qt.ZoomNativeGesture:
            self.zoom_by(1 + e.value(), e.position())       # two fingers on a touchpad
            return True
        return super().viewportEvent(e)

    def mousePressEvent(self, e):
        if self.editor:
            self.editor.finish()
        on_card = isinstance(self.itemAt(e.position().toPoint()), Card)
        if e.button() == Qt.LeftButton and not on_card and self.joining:
            self.cancel()
            return
        if e.button() == Qt.LeftButton and not on_card and e.modifiers() & Qt.ShiftModifier:
            at = self.mapToScene(e.position().toPoint())
            self._band = (at, at)                   # a frame around the cards to choose
            return
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and not on_card):
            self._pan, self._panned = e.position().toPoint(), False
            self.setFocus()
            self.viewport().setCursor(QCursor(Qt.ClosedHandCursor))
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.joining or self._band:
            self._pointer = self.mapToScene(e.position().toPoint())
            if self._band:
                self._band = (self._band[0], self._pointer)
                frame = QRectF(*self._band).normalized()
                self.many = {n.key for n in self.order if frame.intersects(self.cards[n.key].mapRectToScene(QRectF(0, 0, self.cards[n.key].w, self.cards[n.key].h)))}
            self.viewport().update()
            if self._band:
                return
        if self._pan is not None:
            d = e.position().toPoint() - self._pan
            if self._panned or d.manhattanLength() > 4:
                self._panned = True
                self._pan = e.position().toPoint()
                self.pan_by(d.x(), d.y())
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._band:
            self._band = None
            self._say_many()
            self.viewport().update()
            return
        if self._pan is not None:
            self._pan = None
            self.viewport().unsetCursor()
            if not self._panned and e.button() == Qt.LeftButton and self.live is None:
                self.pick("")                               # a click on the ground: ask something new
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        item = self.itemAt(e.position().toPoint())
        if isinstance(item, Card):
            super().mouseDoubleClickEvent(e)
        elif isinstance(item, MapName):
            self.edit_map_name()
        elif e.button() == Qt.LeftButton and not self.live:
            self.write_note(self.mapToScene(e.position().toPoint()) - QPointF(20, 20))

    def contextMenuEvent(self, e):
        if isinstance(self.itemAt(e.pos()), (Card, Link)):
            super().contextMenuEvent(e)
        else:
            self.ground_menu(e.globalPos(), self.mapToScene(e.pos()))

    def keyPressEvent(self, e):
        node = self.nodes.get(self.selected)
        step = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(e.key())
        if step:
            self._walk(*step)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and node:
            self.edit_note(node.key) if node.meta.get("note") else self.opened.emit(node)
        elif e.key() == Qt.Key_Delete and node and node.meta.get("note"):
            self.drop_note(node.key)
        elif e.key() == Qt.Key_Delete and node and not node.section:
            self.delete_requested.emit(node)
        elif e.key() == Qt.Key_F and not e.modifiers():
            self.fit()
        elif e.key() == Qt.Key_Space and node and node.grown():
            self.fold(node.key)
        elif e.key() in (Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus) and not e.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.25 if e.key() != Qt.Key_Minus else 1 / 1.25)
        else:
            super().keyPressEvent(e)

    def _walk(self, dx: int, dy: int):
        """To the nearest card in that direction."""
        if not self.order:
            return
        here = self.cards.get(self.selected)
        if not here:
            self.pick(self.order[0].key)
            return
        best, score = None, 1e18
        for n in self.order:
            c = self.cards[n.key]
            d = c._to - here._to
            ahead, aside = (d.x() * dx, abs(d.y())) if dx else (d.y() * dy, abs(d.x()))
            if c is not here and ahead > 10 and ahead + 2.2 * aside < score:
                best, score = c, ahead + 2.2 * aside
        if best:
            self.pick(best.node.key)
            self.bring(best.node.key)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._resize_ground()
        self._look(self._eye.x(), self._eye.y(), self.zoom)
        self._place_bar()
        self.frame(True)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._place_bar)
        QTimer.singleShot(0, self.frame)

    def drawBackground(self, p: QPainter, rect: QRectF):
        """Flat colour with printing grain that moves with the map but never scales, or with dots, or bare."""
        p.save()
        p.resetTransform()
        w, h = self.viewport().width(), self.viewport().height()
        p.fillRect(0, 0, w, h, QColor(theme.BG))
        o = self.mapFromScene(QPointF(0, 0))
        if self.state.ground == "grain":
            p.setOpacity(0.55)
            p.drawTiledPixmap(QRectF(0, 0, w, h), grain(theme.SURFACE3, 420, 21), QPointF(-o.x() % 256, -o.y() % 256))
        elif self.state.ground == "dots":
            step = 30 * self.zoom
            while step < 20:                        # further away: fewer dots, not a grey mist
                step *= 2
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(theme.BORDER), 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawPoints([QPointF(o.x() % step + i * step, o.y() % step + j * step)
                          for i in range(int(w / step) + 1) for j in range(int(h / step) + 1)])
        p.restore()

    def drawForeground(self, p: QPainter, rect: QRectF):
        """Only while something is being done: guide lines, the frame, a connection on its way."""
        if not (self.guides or self._band or self.joining):
            return
        p.setRenderHint(QPainter.Antialiasing)
        thin = 1.2 / self.zoom
        p.setPen(QPen(QColor(theme.LINK), thin))
        for a, b in self.guides:
            p.drawLine(a, b)
        if self._band:
            fill = QColor(theme.LINK)
            fill.setAlpha(28)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(*self._band).normalized(), 6 / self.zoom, 6 / self.zoom)
        if self.joining in self.cards:
            c = self.cards[self.joining]
            p.setPen(QPen(QColor(theme.LINK), 2 * thin, Qt.DashLine, Qt.RoundCap))
            p.drawLine(c.pos() + QPointF(c.w / 2, c.h / 2), self._pointer)

    def picture(self) -> QPixmap:
        """Everything on the map as one image."""
        r = self.content_rect().adjusted(-40, -40, 40, 40)
        scale = min(1.5, 12000 / max(r.width(), r.height()))
        img = QPixmap(round(r.width() * scale), round(r.height() * scale))
        img.fill(QColor(theme.BG))
        picked, many, self.selected, self.many = self.selected, self.many, "", set()
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.board.render(p, QRectF(img.rect()), r)
        p.end()
        self.selected, self.many = picked, many
        return img

    def refresh_theme(self):
        for c in self.cards.values():
            c.look = ()
            c.set_node(c.node)
        self.viewport().update()


def _bend(p1: QPointF, p2: QPointF, across: bool) -> QPainterPath:
    """A soft line that leaves and arrives straight: sideways (`across`) or up and down."""
    path = QPainterPath(p1)
    if across:
        far = p2.x() - p1.x()
        pull = QPointF(math.copysign(max(26.0, min(120.0, abs(far) * 0.5)), far), 0)
    else:
        pull = QPointF(0, min(60.0, abs(p2.y() - p1.y()) * 0.5 + 6))
    path.cubicTo(p1 + pull, p2 - pull, p2)
    return path
