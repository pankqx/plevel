"""The map: a whole subject on one canvas, as cards joined by stems.

Zoomed in, a card shows its text. Zoomed out, it shows only its headline, in letters that stay
readable, so forty cards can be taken in at a glance. Click a card and your next question grows
from it; the model then sees only the path that leads there, not the whole map.
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QCursor, QDesktopServices, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap, QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import (
    QFrame, QGraphicsItem, QGraphicsObject, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QMenu,
)

from . import icons, motion, theme
from .art import grain, trim
from .controls import IconButton, mix
from .mark import _leaf
from .progress import Progress, left_text
from .render import highlight_html, md_to_html, split_segments
from .scenes import LOOP, Vine, paint_scene
from .tree import CARD_W, GAP_X, Node, arrange, build
from .work_view import now_doing

PAD, TITLE_Y = 18, 16
NEAR, FAR = 0.74, 0.4           # full text above the first, headline and a taste between, headline only below
TALL, TALL_PART = 400, 300      # how much text a card shows before it says "Read on"
ZOOM_MIN, ZOOM_MAX = 0.12, 1.8


def card_html(text: str) -> str:
    out = []
    for seg in split_segments(text):
        if seg.kind == "code":
            out.append(f'<table width="100%" cellpadding="10" cellspacing="0" style="margin-top:4px; margin-bottom:10px;">'
                       f'<tr><td bgcolor="{theme.CODE_BG}">{highlight_html(seg.body, seg.lang, 12)}</td></tr></table>')
        else:
            out.append(md_to_html(seg.body))
    return "".join(out)


class Stem(QGraphicsItem):
    """The line between two cards. It draws itself once, from the older card to the newer."""

    def __init__(self, map_: "MapView"):
        super().__init__()
        self.map = map_
        self.path = QPainterPath()
        self.leaf: tuple[QPointF, float] | None = None
        self.on_path = False
        self.grow = 1.0
        self.setZValue(-1)

    def set_line(self, path: QPainterPath, leaf: tuple[QPointF, float] | None):
        self.prepareGeometryChange()
        self.path, self.leaf = path, leaf
        self.update()

    def boundingRect(self) -> QRectF:
        return self.path.boundingRect().adjusted(-16, -16, 16, 16)

    def paint(self, p: QPainter, option, _=None):
        lod = max(option.levelOfDetailFromTransform(p.worldTransform()), 0.05)
        p.setRenderHint(QPainter.Antialiasing)
        colour = QColor(theme.LINK if self.on_path else theme.SUBTLE)
        p.setPen(QPen(colour, max(2.4 if self.on_path else 1.6, (1.8 if self.on_path else 1.1) / lod), Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawPath(trim(self.path, self.grow, 40))
        if self.leaf and self.grow > 0.6 and lod > 0.3:
            at, turn = self.leaf
            p.translate(at)
            p.rotate(turn)
            k = (self.grow - 0.6) / 0.4
            p.scale(k, k)
            p.setPen(QPen(colour, 1.5))
            p.setBrush(QColor(theme.BG))
            p.drawPath(_leaf(9, 0, 17, 10))


class Card(QGraphicsObject):
    """One card. The node says what is on it; the map says where it goes."""

    def __init__(self, map_: "MapView", node: Node):
        super().__init__()
        self.map, self.node = map_, node
        self.doc = QTextDocument()
        self.doc.setDocumentMargin(0)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.doc.setDefaultTextOption(option)
        self.look: tuple = ()
        self.h, self.title_h, self.full_h, self.shown, self.cut = 120.0, 24.0, 0.0, 0.0, False
        self.hover = 0.0
        self.scene_t = 0.0
        self.scene_kind = ""
        self.offset = QPointF(0, 0)             # how far somebody dragged it from its place
        self._press: QPointF | None = None
        self._moved = False
        self.appear = motion.Glide(map_, 1.0, 380, changed=self._appear)
        self.place = motion.Glide(map_, 1.0, 340, changed=self._move)
        self._from = self._to = QPointF(0, 0)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)

    # ---- contents -----------------------------------------------------
    @property
    def part(self) -> bool:
        return bool(self.node.section)

    def title_font(self):
        return theme.font(15 if self.part else 17, 700, display=not self.part)

    def set_node(self, node: Node) -> bool:
        """Take over a new version of the node. Returns True when the height changed."""
        self.node = node
        look = (node.title, node.body, node.state, theme.NAME, bool(node.meta.get("busy_parts")), node.meta.get("by"), bool(node.meta.get("file")),
                len(node.meta.get("sources") or []))
        if look == self.look:
            return False
        self.look = look
        fm = QFontMetricsF(self.title_font())
        self.title_h = fm.boundingRect(QRectF(0, 0, CARD_W - 2 * PAD, 400), Qt.TextWordWrap | Qt.AlignLeft, node.title).height()
        self.title_h = min(self.title_h, fm.lineSpacing() * 4 + 2)
        self.doc.setDefaultStyleSheet(theme.document_css(14).replace("150%", "138%")
                                      + f"pre, pre span {{ font-family: {theme.MONO_CSS}; }}")
        self.doc.setIndentWidth(20)
        self.doc.setHtml(card_html(node.body) if node.body.strip() else "")
        self.doc.setTextWidth(CARD_W - 2 * PAD)
        self.full_h = self.doc.size().height() if node.body.strip() else 0.0
        limit = TALL_PART if self.part else TALL
        self.cut = self.full_h > limit + 24
        self.shown = shown = self._whole_lines(limit) if self.cut else self.full_h
        h = TITLE_Y + self.title_h + (8 + shown if shown else 0) + PAD
        if node.state == "run":
            slim = node.body or node.meta.get("busy_parts")
            h += (20 if node.body else 92) if self.part else 26 if slim else 126
        elif node.state == "wait":
            h += 14
        if self.cut:
            h += 22
        if self.file():
            h += 46
        if self.footer():
            h += 24
        changed = abs(h - self.h) > 0.5
        if changed:
            self.prepareGeometryChange()
            self.h = h
        node.h = h
        self.update()
        return changed

    def _whole_lines(self, limit: float) -> float:
        """The height that ends below a line of text, so no line is cut through the middle."""
        best, layout, block = 0.0, self.doc.documentLayout(), self.doc.begin()
        while block.isValid():
            top, text = layout.blockBoundingRect(block).top(), block.layout()
            for i in range(text.lineCount()):
                ln = text.lineAt(i)
                bottom = top + ln.y() + ln.height()
                if bottom > limit:
                    return best or limit
                best = max(best, bottom)
            block = block.next()
        return best or limit

    def file(self) -> Path | None:
        """The Word file or presentation this card made."""
        info = None if self.part or self.node.state else self.node.meta.get("file")
        return Path(info["path"]) if info else None

    def file_box(self) -> QRectF:
        return QRectF(PAD, self.h - PAD - (24 if self.footer() else 0) - 36, CARD_W - 2 * PAD, 38)

    def footer(self) -> str:
        n = self.node
        if self.part or n.state or not n.answer_id:
            return ""
        bits = []
        count = len(n.meta.get("sources") or [])
        if count:
            bits.append(f"{count} source{'s' if count > 1 else ''}")
        who = n.meta.get("by") or n.meta.get("model") or ""
        return ", ".join(bits + ([who] if who else []))

    # ---- movement -----------------------------------------------------
    def _appear(self):
        self.setOpacity(self.appear.value)
        self.setScale(0.94 + 0.06 * self.appear.value)
        self.setTransformOriginPoint(QPointF(0, 30))

    def _move(self):
        k = self.place.value
        self.setPos(self._from + (self._to - self._from) * k)
        self.map.follow_stems(self)

    def go_to(self, pos: QPointF, at_once: bool):
        if pos == self._to and not at_once:
            return
        self._from, self._to = (pos if at_once else self.pos()), pos
        self.place.jump(1.0 if at_once else 0.0)
        self.place.to(1.0)

    # ---- painting -----------------------------------------------------
    def boundingRect(self) -> QRectF:
        return QRectF(-3, -18, CARD_W + 34, self.h + 21)

    def shape(self) -> QPainterPath:
        p = QPainterPath()
        p.addRect(QRectF(0, 0, CARD_W + (26 if self.node.grown() else 0), self.h))
        p.addRect(self.corner())
        return p

    def corner(self) -> QRectF:
        """The two small buttons: read it at full size, and everything else."""
        return QRectF(CARD_W - 68, -15, 60, 29)

    def knob(self) -> QRectF:
        return QRectF(CARD_W - 1, 13, 24, 24)

    def paint(self, p: QPainter, option, _=None):
        n = self.node
        lod = option.levelOfDetailFromTransform(p.worldTransform())
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, CARD_W, self.h)
        picked = self.map.selected == n.key
        waiting = n.state == "wait"
        pen = Qt.NoPen
        if picked:
            pen = QPen(QColor(theme.LINK), max(2.0, 2.0 / lod))
        elif waiting:
            pen = QPen(QColor(theme.SUBTLE), 1.4, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush if waiting else mix(theme.SURFACE2, theme.SURFACE3, 0.35 * self.hover))
        p.drawRoundedRect(r, theme.R_LG, theme.R_LG)
        ink = QColor(theme.MUTED if waiting else theme.TEXT)
        if lod < NEAR:
            self._paint_far(p, r, lod, ink)
        else:
            self._paint_near(p, r, ink)
            if (picked or self.hover) and not n.state:
                box = self.corner()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme.SURFACE3))
                p.drawRoundedRect(box, theme.R_MD, theme.R_MD)
                icons.paint(p, "maximize-2", box.x() + 8, box.y() + 7, 15, theme.TEXT)
                icons.paint(p, "ellipsis", box.x() + 37, box.y() + 7, 15, theme.TEXT)
        if n.grown() and (self.hover > 0.4 or n.folded) and lod > 0.3:
            k = self.knob()
            p.setPen(QPen(QColor(theme.SUBTLE), 1.4))
            p.setBrush(QColor(theme.BG))
            p.drawEllipse(k)
            p.setPen(QColor(theme.TEXT))
            p.setFont(theme.font(12, 600))
            p.drawText(k, Qt.AlignCenter, str(len(n.everything())) if n.folded else "–")

    def _paint_far(self, p: QPainter, r: QRectF, lod: float, ink: QColor):
        """Seen from further away: the headline as large as it needs to be, and while there is
        room, how the text begins, also at a readable size."""
        box = r.adjusted(PAD, 14, -PAD, -10)
        px = min((14.5 if self.part else 16) / lod, 58)
        while True:
            f = theme.font(round(px), 700, display=True)
            need = QFontMetricsF(f).boundingRect(QRectF(0, 0, box.width(), 4000), Qt.TextWordWrap | Qt.AlignLeft, self.node.title)
            if px <= 12 or (need.height() <= box.height() and need.width() <= box.width() + 1):
                break
            px *= 0.88
        p.setClipRect(r, Qt.IntersectClip)
        p.setFont(f)
        p.setPen(ink)
        p.drawText(box, Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, self.node.title)
        if self.node.state == "run":
            size = 4.5 / max(lod, 0.3)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.LIVE))
            p.drawEllipse(QPointF(CARD_W - 12 - size, 12 + size), size, size)
        if lod < FAR or not self.node.body:
            return
        f = theme.font(round(min(12.5 / lod, 24)))
        fm = QFontMetricsF(f)
        top = box.top() + need.height() + 6
        lines = int((box.bottom() - top) / fm.lineSpacing())
        if lines < 1:
            return
        words, out, line = self.doc.toPlainText().split(), [], ""
        for i, w in enumerate(words):
            wider = f"{line} {w}".strip()
            if fm.horizontalAdvance(wider) <= box.width():
                line = wider
                continue
            out.append(line)
            line = w
            if len(out) == lines:
                out[-1] = fm.elidedText(out[-1] + " …", Qt.ElideRight, box.width())
                break
        else:
            out.append(line)
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        for i, ln in enumerate(out[:lines]):
            p.drawText(QPointF(box.x(), top + fm.ascent() + i * fm.lineSpacing()), ln)

    def _paint_near(self, p: QPainter, r: QRectF, ink: QColor):
        n = self.node
        p.setPen(ink)
        p.setFont(self.title_font())
        p.drawText(QRectF(PAD, TITLE_Y, CARD_W - 2 * PAD, self.title_h), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, n.title)
        y = TITLE_Y + self.title_h
        if self.full_h:
            y += 8
            shown = self.shown
            p.save()
            clip = QRectF(0, 0, CARD_W - 2 * PAD, shown)
            p.translate(PAD, y)
            p.setClipRect(clip.adjusted(-2, 0, 2, 0), Qt.IntersectClip)
            self.doc.drawContents(p, clip)
            p.restore()
            y += shown
        if self.cut:
            p.setFont(theme.font(13, 600))
            p.setPen(QColor(theme.LINK))
            p.drawText(QRectF(PAD, y + 1, 200, 22), Qt.AlignLeft | Qt.AlignVCenter, "Read on")
            y += 22
        if n.state == "run":
            self._paint_work(p, y)
        elif n.state == "wait":
            p.setFont(theme.font(12))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(PAD, y + 1, 200, 18), Qt.AlignLeft | Qt.AlignVCenter, "waiting")
        if path := self.file():
            box = self.file_box()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.SURFACE3))
            p.drawRoundedRect(box, theme.R_SM, theme.R_SM)
            icons.paint(p, "presentation" if n.meta["file"].get("kind") == "slides" else "file-text", box.x() + 11, box.y() + 10, 18, theme.LINK)
            p.setFont(theme.font(13, 600))
            p.setPen(QColor(theme.TEXT))
            p.drawText(box.adjusted(39, 0, -60, 0), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(path.name, Qt.ElideMiddle, int(box.width() - 99)))
            p.setPen(QColor(theme.LINK))
            p.drawText(box.adjusted(0, 0, -12, 0), Qt.AlignRight | Qt.AlignVCenter, "Open")
        foot = self.footer()
        if foot:
            p.setFont(theme.font(12))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(PAD, self.h - PAD - 14, CARD_W - 2 * PAD, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(foot, Qt.ElideRight, CARD_W - 2 * PAD))

    def _paint_work(self, p: QPainter, y: float):
        n, m = self.node, self.map
        inner = QRectF(PAD, y + 6, CARD_W - 2 * PAD, 110)
        if self.part:                               # one part of several: a small scene, or just the pen
            if n.body:
                Vine.line(p, PAD, y + 10, CARD_W - 2 * PAD, self.scene_t, dash=True)
            else:
                paint_scene(p, self.scene_kind or "think", self.scene_t, QRectF(PAD, y + 4, 110, 76), "SURFACE2")
            return
        pct, left = m.percent, m.left
        if n.body or n.meta.get("busy_parts"):      # text is coming: only the line and the number stay
            p.setFont(theme.font(13, 600))
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(PAD, y + 4, CARD_W - 2 * PAD, 20), Qt.AlignRight | Qt.AlignVCenter, f"{round(pct)}%")
            Vine.line(p, PAD, y + 14, CARD_W - 2 * PAD - 46, pct / 100)
            return
        y += 8                                      # air between the question and the drawing
        paint_scene(p, self.scene_kind or "think", self.scene_t, QRectF(PAD - 6, y + 4, 128, 88), "SURFACE2")
        p.setFont(theme.font(34, 700, display=True))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(PAD + 128, y + 8, inner.width() - 128, 42), Qt.AlignRight | Qt.AlignVCenter, f"{round(pct)}%")
        p.setFont(theme.font(13))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(PAD + 118, y + 50, inner.width() - 118, 20), Qt.AlignRight | Qt.AlignVCenter, left)
        Vine.line(p, PAD, y + 104, inner.width(), pct / 100)

    # ---- mouse --------------------------------------------------------
    def hoverEnterEvent(self, _):
        self.hover = 1.0
        self.update()

    def hoverLeaveEvent(self, _):
        self.hover = 0.0
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press, self._moved = e.scenePos(), False
            e.accept()
        else:
            e.ignore()

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        if not self._moved and (e.screenPos() - e.buttonDownScreenPos(Qt.LeftButton)).manhattanLength() < 6:
            return
        self._moved = True
        self.map.drag(self, e.scenePos() - self._press)
        self._press = e.scenePos()

    def mouseReleaseEvent(self, e):
        if self._press is None:
            return
        self._press = None
        if self._moved:
            self.map.dropped()
        elif self.map.zoom >= NEAR and self.corner().contains(e.pos()) and not self.node.state:
            self.map.pick(self.node.key)
            if e.pos().x() < self.corner().center().x():
                self.map.opened.emit(self.node)
            else:
                self.map.menu(self.node, e.screenPos())
        elif self.map.zoom >= NEAR and self.file() and self.file_box().contains(e.pos()):
            self.map.pick(self.node.key)
            self.map.open_file(self.file())
        elif self.node.grown() and self.knob().adjusted(-4, -4, 4, 4).contains(e.pos()):
            self.map.fold(self.node.key)
        elif self.cut and self.map.selected == self.node.key:
            self.map.opened.emit(self.node)
        else:
            self.map.pick(self.node.key)

    def mouseDoubleClickEvent(self, e):
        self.map.pick(self.node.key)
        self.map.opened.emit(self.node)

    def contextMenuEvent(self, e):
        self.map.pick(self.node.key)
        self.map.menu(self.node, e.screenPos())


class MapView(QGraphicsView):
    picked = Signal(object)             # Node, or None for the empty ground
    opened = Signal(object)             # Node: read it in the thread
    copy_requested = Signal(object)
    save_requested = Signal(object, str)
    delete_requested = Signal(object)
    missing = Signal(str)               # a file that is not there any more
    arranged = Signal()                 # something was dragged or folded: worth saving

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
        self.folded: set[str] = set()
        self.offsets: dict[str, list[float]] = {}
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
        for icon, tip, fn in (("minus", "Smaller (Ctrl+scroll)", lambda: self.zoom_by(1 / 1.25)),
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
        self._clock = QTimer(self)
        self._clock.setInterval(40)
        self._clock.timeout.connect(self._tick)

    # ---- content ------------------------------------------------------
    def show_tree(self, rows: list[dict], selected: str = "", live: dict | None = None, fresh: bool = False):
        """Bring the canvas in line with the chat. `fresh` means another chat was opened."""
        if fresh:
            for it in (*self.cards.values(), *self.stems.values()):
                self.board.removeItem(it)
            self.cards.clear()
            self.stems.clear()
        self.live = live
        roots = build(rows, live)
        self.nodes = {n.key: n for r in roots for n in (r, *r.everything())}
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
        self.order = arrange(roots, self.folded)
        shown = {n.key for n in self.order}
        for key in [k for k in self.cards if k not in self.nodes]:
            self.board.removeItem(self.cards.pop(key))
        for key in [k for k in self.stems if k not in shown]:
            self.board.removeItem(self.stems.pop(key))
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
            stem.on_path = n.key in path
            self._draw_stem(n)
        for card in new:
            if not fresh:
                card.appear.jump(0.0)
                card.appear.to(1.0)
        self._resize_ground()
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

    def _spot(self, n: Node) -> QPointF:
        """Where a card belongs, moved by how far it or anything before it was dragged."""
        x, y = n.col * (CARD_W + GAP_X), n.y
        up = n
        while up:
            d = self.offsets.get(up.key)
            if d:
                x, y = x + d[0], y + d[1]
            up = up.above
        return QPointF(x, y)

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
        for c in n.grown():
            if c.key in self.stems:
                self._draw_stem(c)

    def _draw_stem(self, n: Node):
        a, b = self.cards.get(n.above.key), self.cards.get(n.key)
        stem = self.stems.get(n.key)
        if not a or not b or not stem:
            return
        leaf = None
        start, end = a.pos(), b.pos()
        siblings = [p for p in n.above.parts if p.col == n.col] if n.section else []
        if n.above.flow is n:                       # straight down
            p1, p2 = start + QPointF(34, a.h), end + QPointF(34, 0)
            path = QPainterPath(p1)
            bend = min(40.0, abs(p2.y() - p1.y()) * 0.5 + 6)
            path.cubicTo(p1 + QPointF(0, bend), p2 - QPointF(0, bend), p2)
        elif siblings and siblings[0] is not n and n.key not in self.offsets:   # a part under another part: down from that one
            up = self.cards[siblings[siblings.index(n) - 1].key]
            p1, p2 = up.pos() + QPointF(34, up.h), end + QPointF(34, 0)
            path = QPainterPath(p1)
            path.lineTo(p2)
        else:                                       # out to the right
            p1, p2 = start + QPointF(CARD_W, 25), end + QPointF(0, 25)
            path = QPainterPath(p1)
            reach = max(26.0, min(120.0, abs(p2.x() - p1.x()) * 0.5))
            path.cubicTo(p1 + QPointF(reach, 0), p2 - QPointF(reach, 0), p2)
            if not n.section:                       # a side question puts out a leaf where it leaves the card
                leaf = (path.pointAtPercent(path.percentAtLength(15)), -42)
        stem.set_line(path, leaf)

    # ---- camera -------------------------------------------------------
    def _resize_ground(self):
        """Room to look past the outermost cards."""
        r = self.content_rect()
        w, h = self.viewport().width() / ZOOM_MIN, self.viewport().height() / ZOOM_MIN
        self.board.setSceneRect(r.adjusted(-w, -h, w, h))

    def content_rect(self) -> QRectF:
        r = QRectF()
        for n in self.order:
            r = r.united(QRectF(self.cards[n.key]._to, self.cards[n.key].boundingRect().size()))
        return r if not r.isNull() else QRectF(0, 0, CARD_W, 200)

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
        """The whole map in one look."""
        self._auto = True
        self._show_rect(self.content_rect(), 1.0, ZOOM_MIN)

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
                r = r.united(QRectF(self.cards[key]._to, QPointF(CARD_W, self.cards[key].h) + self.cards[key]._to))
        self._show_rect(r, 1.0, 0.76 if n.parts else 1.0, at_once)

    def _show_rect(self, r: QRectF, most: float, least: float, at_once: bool = False):
        vw, vh = max(self.viewport().width(), 200), max(self.viewport().height(), 150)
        z = max(least, min(most, (vw - 48) / r.width(), (vh - 48) / r.height()))
        x, y = r.center().x(), r.center().y()
        if r.width() * z > vw - 40:                         # too much: start at its top left corner
            x = r.left() + (vw / 2 - 24) / z
        if r.height() * z > vh - 40:
            y = r.top() + (vh / 2 - 24) / z
        a, b, c = self._cam_to
        if at_once or abs(a - x) * z > 3 or abs(b - y) * z > 3 or abs(c - z) > 0.01:
            self.fly(x, y, z, at_once)

    def bring(self, key: str):
        """Move just enough to make one card visible."""
        card = self.cards.get(key)
        if not card:
            return
        vw, vh, z = self.viewport().width(), self.viewport().height(), self.zoom
        r = QRectF(card._to, card._to + QPointF(CARD_W, card.h)).adjusted(-24, -24, 24, 24)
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
        self.selected = key
        self.setFocus()
        self.picked.emit(self.nodes.get(key))
        self._mark_path()

    def _mark_path(self):
        path = self.path_keys()
        for key, stem in self.stems.items():
            stem.on_path = key in path
            stem.update()
        self.viewport().update()

    def fold(self, key: str):
        self.folded ^= {key}
        self.arranged.emit()

    def drag(self, card: Card, by: QPointF):
        d = self.offsets.setdefault(card.node.key, [0.0, 0.0])
        d[0] += by.x()
        d[1] += by.y()
        for n in (card.node, *card.node.everything()):      # what grew from it comes along
            c = self.cards.get(n.key)
            if c:
                c._to = c._to + by
                c._from = c._to
                c.place.jump(1.0)
                c.setPos(c._to)
                self.follow_stems(c)

    def dropped(self):
        self.arranged.emit()

    def menu(self, node: Node, at: QPoint):
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        m.addAction("Read it at full size", lambda: self.opened.emit(node))
        m.addAction("Copy", lambda: self.copy_requested.emit(node))
        if path := self.cards[node.key].file():
            m.addAction("Open the file", lambda: self.open_file(path))
            m.addAction("Show it in its folder", lambda: self.open_file(path.parent))
        if node.answer_id:
            save = m.addMenu("Save as")
            for kind, label in (("word", "Word document (.docx)"), ("slides", "Presentation (.pptx)"), ("pdf", "PDF"),
                                ("markdown", "Markdown (.md)")):
                save.addAction(label, lambda k=kind: self.save_requested.emit(node, k))
        if node.grown():
            m.addAction("Unfold" if node.folded else "Fold what grew from it", lambda: self.fold(node.key))
        if self.offsets:
            m.addAction("Tidy up the map", self.tidy)
        if not node.section:
            m.addSeparator()
            m.addAction("Delete this card\tDel", lambda: self.delete_requested.emit(node))
        m.popup(at)

    def open_file(self, path: Path):
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self.missing.emit(path.name)

    def tidy(self):
        self.offsets.clear()
        self.arranged.emit()

    def _place_bar(self):
        self.bar.adjustSize()
        self.bar.move(self.viewport().width() - self.bar.width() - 16, self.viewport().height() - self.bar.height() - 10)

    # ---- events -------------------------------------------------------
    def wheelEvent(self, e):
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
        on_card = isinstance(self.itemAt(e.position().toPoint()), Card)
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and not on_card):
            self._pan, self._panned = e.position().toPoint(), False
            self.setFocus()
            self.viewport().setCursor(QCursor(Qt.ClosedHandCursor))
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position().toPoint() - self._pan
            if self._panned or d.manhattanLength() > 4:
                self._panned = True
                self._pan = e.position().toPoint()
                self.pan_by(d.x(), d.y())
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan is not None:
            self._pan = None
            self.viewport().unsetCursor()
            if not self._panned and e.button() == Qt.LeftButton and self.live is None:
                self.pick("")                               # a click on the ground: ask something new
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        node = self.nodes.get(self.selected)
        step = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(e.key())
        if step:
            self._walk(*step)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and node:
            self.opened.emit(node)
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
        """Flat colour with a little printing grain that moves with the map but never scales."""
        p.save()
        p.resetTransform()
        w, h = self.viewport().width(), self.viewport().height()
        p.fillRect(0, 0, w, h, QColor(theme.BG))
        o = self.mapFromScene(QPointF(0, 0))
        p.setOpacity(0.55)
        p.drawTiledPixmap(QRectF(0, 0, w, h), grain(theme.SURFACE3, 420, 21), QPointF(-o.x() % 256, -o.y() % 256))
        p.restore()

    def picture(self) -> QPixmap:
        """Everything on the map as one image."""
        r = self.content_rect().adjusted(-40, -40, 40, 40)
        scale = min(1.5, 12000 / max(r.width(), r.height()))
        img = QPixmap(round(r.width() * scale), round(r.height() * scale))
        img.fill(QColor(theme.BG))
        picked, self.selected = self.selected, ""
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.board.render(p, QRectF(img.rect()), r)
        p.end()
        self.selected = picked
        return img

    def refresh_theme(self):
        for c in self.cards.values():
            c.look = ()
            c.set_node(c.node)
        self.viewport().update()

