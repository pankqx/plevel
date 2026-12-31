"""What stands on the map: cards, the stems between them, connections somebody drew, and the map's name.

A `Card` shows a `Node`; the node says what is on it, `MapView` says where it goes.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QTextDocument, QTextOption
from PySide6.QtWidgets import QGraphicsItem, QGraphicsObject

from . import icons, motion, theme
from .art import trim
from .controls import mix
from .mark import _leaf
from .render import highlight_html, md_to_html, split_segments
from .scenes import Vine, paint_scene
from .tree import CARD_W, Node

PAD, TITLE_Y = 18, 16
NEAR, FAR = 0.74, 0.4           # full text above the first, headline and a taste between, headline only below
TALL, TALL_PART = 400, 300      # how much text a card shows before it says "Read on"
TOOLS = 29                      # one small button on a card's corner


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

    def __init__(self, map_):
        super().__init__()
        self.map = map_
        self.path = QPainterPath()
        self.leaf: tuple[QPointF, float] | None = None
        self.on_path = False
        self.ink = ""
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
        colour = QColor(theme.INKS[theme.NAME][self.ink][1] if self.ink in theme.INKS[theme.NAME]
                        else theme.LINK if self.on_path else theme.SUBTLE)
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

    def __init__(self, map_, node: Node):
        super().__init__()
        self.map, self.node = map_, node
        self.doc = QTextDocument()
        self.doc.setDocumentMargin(0)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.doc.setDefaultTextOption(option)
        self.look: tuple = ()
        self.w, self.h, self.title_h, self.full_h, self.shown, self.cut = float(CARD_W), 120.0, 24.0, 0.0, 0.0, False
        self.hover = 0.0
        self.scene_t = 0.0
        self.scene_kind = ""
        self._press: QPointF | None = None
        self._moved = False
        self._size: tuple[float, float] | None = None       # its size when somebody took the corner
        self.appear = motion.Glide(map_, 1.0, 380, changed=self._appear)
        self.place = motion.Glide(map_, 1.0, 340, changed=self._move)
        self._from = self._to = QPointF(0, 0)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.PointingHandCursor)

    # ---- contents -----------------------------------------------------
    @property
    def part(self) -> bool:
        return bool(self.node.section)

    @property
    def note(self) -> bool:
        return bool(self.node.meta.get("note"))

    def fill(self) -> QColor:
        return mix(theme.ink(self.node.ink)[0], theme.SURFACE3, 0.35 * self.hover)

    def title_font(self):
        return theme.font(15 if self.part else 17, 700, display=not self.part)

    def set_node(self, node: Node) -> bool:
        """Take over a new version of the node. Returns True when the size changed."""
        self.node = node
        look = (node.title, node.body, node.state, theme.NAME, bool(node.meta.get("busy_parts")), node.meta.get("by"), bool(node.meta.get("file")),
                len(node.meta.get("sources") or []), node.w, node.want_h, node.ink)
        if look == self.look:
            return False
        self.look = look
        before = (self.w, self.h)
        self.prepareGeometryChange()
        self.w, inner = node.w, node.w - 2 * PAD
        fm = QFontMetricsF(self.title_font())
        self.title_h = fm.boundingRect(QRectF(0, 0, inner, 400), Qt.TextWordWrap | Qt.AlignLeft, node.title).height() if node.title else 0.0
        self.title_h = min(self.title_h, fm.lineSpacing() * 4 + 2)
        self.doc.setDefaultStyleSheet(theme.document_css(14).replace("150%", "138%")
                                      + f"pre, pre span {{ font-family: {theme.MONO_CSS}; }}")
        self.doc.setIndentWidth(20)
        self.doc.setHtml(card_html(node.body) if node.body.strip() else "")
        self.doc.setTextWidth(inner)
        self.full_h = self.doc.size().height() if node.body.strip() else 0.0
        around = TITLE_Y + self.title_h + PAD + (46 if self.file() else 0) + (24 if self.footer() else 0) + (8 if self.full_h and node.title else 0)
        want = 0.0 if node.state else node.want_h               # while it is written, a card is as tall as it needs to be
        if want:
            self.cut = around + self.full_h > want + 2
            room = want - around - 22
            self.shown = 0.0 if self.cut and room < 18 else self._whole_lines(room) if self.cut else self.full_h
        else:
            limit = TALL_PART if self.part else TALL
            self.cut = self.full_h > limit + 24
            self.shown = self._whole_lines(limit) if self.cut else self.full_h
        h = max(want, around + self.shown + (22 if self.cut else 0))
        if node.state == "run":
            slim = node.body or node.meta.get("busy_parts")
            h += (20 if node.body else 92) if self.part else 26 if slim else 126
        elif node.state == "wait":
            h += 14
        self.h = node.h = h
        self.update()
        return abs(self.w - before[0]) > 0.5 or abs(self.h - before[1]) > 0.5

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
        return QRectF(PAD, self.h - PAD - (24 if self.footer() else 0) - 36, self.w - 2 * PAD, 38)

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
        self.map.loose.pop(self, None)
        self._from, self._to = (pos if at_once else self.pos()), pos
        self.place.jump(1.0 if at_once else 0.0)
        self.place.to(1.0)

    def aim(self, pos: QPointF, now: bool):
        """While somebody drags: be there now, or let `MapView` pull it along behind."""
        self.place._anim.stop()
        self.place.value = self.place.target = 1.0
        self._from = self._to = pos
        if now:
            self.map.loose.pop(self, None)
            self.setPos(pos)
            self.map.follow_stems(self)

    # ---- painting -----------------------------------------------------
    def boundingRect(self) -> QRectF:
        return QRectF(-3, -18, self.w + 34, self.h + 21)

    def shape(self) -> QPainterPath:
        p = QPainterPath()
        p.addRect(QRectF(0, 0, self.w + (26 if self.node.grown() else 0), self.h))
        p.addRect(self.corner())
        return p

    def corner(self) -> QRectF:
        """The three small buttons: colour, read it at full size (a note: write), and everything else."""
        return QRectF(self.w - 3 * TOOLS - 12, -15, 3 * TOOLS + 4, 29)

    def grip(self) -> QRectF:
        """Take it here to change the size."""
        return QRectF(self.w - 24, self.h - 24, 26, 26)

    def knob(self) -> QRectF:
        """Folds away what grew from this card."""
        return QRectF(self.w - 1, 13, 24, 24)

    def paint(self, p: QPainter, option, _=None):
        n = self.node
        lod = option.levelOfDetailFromTransform(p.worldTransform())
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.w, self.h)
        picked = self.map.selected == n.key or n.key in self.map.many
        waiting = n.state == "wait"
        pen = Qt.NoPen
        if picked:
            pen = QPen(QColor(theme.LINK), max(2.0, 2.0 / lod))
        elif waiting:
            pen = QPen(QColor(theme.SUBTLE), 1.4, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush if waiting else self.fill())
        if self.note:                               # a sheet of paper with a corner turned over
            p.drawPath(self._sheet())
            p.setPen(QPen(QColor(theme.ink(n.ink)[1]), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPolyline([QPointF(self.w - 20, 0), QPointF(self.w - 20, 20), QPointF(self.w, 20)])
        else:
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
                for i, icon in enumerate(("palette", "pencil" if self.note else "maximize-2", "ellipsis")):
                    icons.paint(p, icon, box.x() + 9 + TOOLS * i, box.y() + 7, 15, theme.TEXT)
                p.setPen(QPen(QColor(theme.SUBTLE), 1.5, Qt.SolidLine, Qt.RoundCap))
                for d in (6, 11):                   # the grip
                    p.drawLine(QPointF(self.w - 6 - d, self.h - 7), QPointF(self.w - 7, self.h - 6 - d))
        if n.grown() and (self.hover > 0.4 or n.folded) and lod > 0.3:
            k = self.knob()
            p.setPen(QPen(QColor(theme.SUBTLE), 1.4))
            p.setBrush(QColor(theme.BG))
            p.drawEllipse(k)
            p.setPen(QColor(theme.TEXT))
            p.setFont(theme.font(12, 600))
            p.drawText(k, Qt.AlignCenter, str(len(n.everything())) if n.folded else "–")

    def _sheet(self) -> QPainterPath:
        w, h, r = self.w, self.h, theme.R_SM
        p = QPainterPath(QPointF(r, 0))
        p.lineTo(w - 20, 0)
        p.lineTo(w, 20)
        p.lineTo(w, h - r)
        p.quadTo(w, h, w - r, h)
        p.lineTo(r, h)
        p.quadTo(0, h, 0, h - r)
        p.lineTo(0, r)
        p.quadTo(0, 0, r, 0)
        return p

    def _paint_far(self, p: QPainter, r: QRectF, lod: float, ink: QColor):
        """Seen from further away: the headline as large as it needs to be, and while there is
        room, how the text begins, also at a readable size."""
        box = r.adjusted(PAD, 14, -PAD, -10)
        title = self.node.title or " ".join(self.doc.toPlainText().split())
        px = min((14.5 if self.part else 16) / lod, 58)
        while True:
            f = theme.font(round(px), 700, display=True)
            need = QFontMetricsF(f).boundingRect(QRectF(0, 0, box.width(), 4000), Qt.TextWordWrap | Qt.AlignLeft, title)
            if px <= 12 or (need.height() <= box.height() and need.width() <= box.width() + 1):
                break
            px *= 0.88
        p.setClipRect(r, Qt.IntersectClip)
        p.setFont(f)
        p.setPen(ink)
        p.drawText(box, Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, title)
        if self.node.state == "run":
            size = 4.5 / max(lod, 0.3)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.LIVE))
            p.drawEllipse(QPointF(self.w - 12 - size, 12 + size), size, size)
        if lod < FAR or not self.node.body or not self.node.title:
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
        p.drawText(QRectF(PAD, TITLE_Y, self.w - 2 * PAD, self.title_h), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, n.title)
        y = TITLE_Y + self.title_h
        if self.shown:
            y += 8 if n.title else 0
            shown = self.shown
            p.save()
            clip = QRectF(0, 0, self.w - 2 * PAD, shown)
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
            p.drawText(QRectF(PAD, self.h - PAD - 14, self.w - 2 * PAD, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(foot, Qt.ElideRight, self.w - 2 * PAD))

    def _paint_work(self, p: QPainter, y: float):
        n, m = self.node, self.map
        inner = QRectF(PAD, y + 6, self.w - 2 * PAD, 110)
        if self.part:                               # one part of several: a small scene, or just the pen
            if n.body:
                Vine.line(p, PAD, y + 10, self.w - 2 * PAD, self.scene_t, dash=True)
            else:
                paint_scene(p, self.scene_kind or "think", self.scene_t, QRectF(PAD, y + 4, 110, 76), theme.ink(n.ink)[0])
            return
        pct, left = m.percent, m.left
        if n.body or n.meta.get("busy_parts"):      # text is coming: only the line and the number stay
            p.setFont(theme.font(13, 600))
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(PAD, y + 4, self.w - 2 * PAD, 20), Qt.AlignRight | Qt.AlignVCenter, f"{round(pct)}%")
            Vine.line(p, PAD, y + 14, self.w - 2 * PAD - 46, pct / 100)
            return
        y += 8                                      # air between the question and the drawing
        paint_scene(p, self.scene_kind or "think", self.scene_t, QRectF(PAD - 6, y + 4, 128, 88), theme.ink(n.ink)[0])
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

    def hoverMoveEvent(self, e):
        grip = self.map.zoom >= NEAR and self.grip().contains(e.pos()) and not self.node.state
        self.setCursor(Qt.CrossCursor if self.map.joining else Qt.SizeFDiagCursor if grip else Qt.PointingHandCursor)

    def hoverLeaveEvent(self, _):
        self.hover = 0.0
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            e.ignore()
            return
        self._press, self._moved = e.scenePos(), False
        grip = self.map.zoom >= NEAR and self.grip().contains(e.pos()) and not self.node.state
        self._size = (self.w, self.h) if grip and not self.map.joining else None
        e.accept()

    def mouseMoveEvent(self, e):
        if self._press is None or self.map.joining:
            return
        if not self._moved:
            if (e.screenPos() - e.buttonDownScreenPos(Qt.LeftButton)).manhattanLength() < 6:
                return
            self._moved = True
            if self._size:
                self.map.state.remember()
            else:
                self.map.grab_cards(self, alone=bool(e.modifiers() & Qt.AltModifier))
        by = e.scenePos() - self._press
        if self._size:
            self.map.resize_cards(self, self._size[0] + by.x(), self._size[1] + by.y())
        else:
            self.map.drag(by)

    def mouseReleaseEvent(self, e):
        if self._press is None:
            return
        self._press = None
        n, m, near = self.node, self.map, self.map.zoom >= NEAR
        if self._moved:
            m.dropped()
        elif m.joining:
            m.join(n.key)
        elif e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            m.toggle(n.key)
        elif near and self.corner().contains(e.pos()) and not n.state:
            m.pick(n.key)
            tool = int((e.pos().x() - self.corner().x()) // (TOOLS + 1.4))
            if tool == 0:
                m.ink_menu(n).popup(e.screenPos())
            elif tool == 1:
                m.edit_note(n.key) if self.note else m.opened.emit(n)
            else:
                m.menu(n, e.screenPos())
        elif near and self.file() and self.file_box().contains(e.pos()):
            m.pick(n.key)
            m.open_file(self.file())
        elif n.grown() and self.knob().adjusted(-4, -4, 4, 4).contains(e.pos()):
            m.fold(n.key)
        elif self.cut and not self.note and m.selected == n.key and e.pos().y() > TITLE_Y + self.title_h:
            m.opened.emit(n)
        else:
            m.pick(n.key)

    def mouseDoubleClickEvent(self, e):
        n, m = self.node, self.map
        if n.state or m.joining:
            return
        if m.zoom >= NEAR and self.grip().contains(e.pos()):
            m.usual_size(n.key)
        elif self.note:
            m.edit_note(n.key)
        elif e.pos().y() < TITLE_Y + self.title_h + 2 and m.zoom >= FAR:
            m.edit_name(n.key)
        else:
            m.pick(n.key)
            m.opened.emit(n)

    def contextMenuEvent(self, e):
        self.map.pick(self.node.key)
        self.map.menu(self.node, e.screenPos())


class Link(QGraphicsItem):
    """A connection somebody drew between two cards: dashed, with an open ring at both ends, like
    the roots on the poster."""

    def __init__(self, map_, a: str, b: str):
        super().__init__()
        self.map, self.a, self.b = map_, a, b
        self.path, self.ends = QPainterPath(), (QPointF(), QPointF())
        self.setZValue(-0.5)
        self.setAcceptHoverEvents(True)
        self.setToolTip("A connection you made. Questions from one card also see the other. Right-click to remove it.")

    def follow(self):
        a, b = (QRectF(c.pos(), c.pos() + QPointF(c.w, c.h)) for c in (self.map.cards[self.a], self.map.cards[self.b]))
        dx, dy = b.center().x() - a.center().x(), b.center().y() - a.center().y()
        beside = abs(dx) - (a.width() + b.width()) / 2 >= abs(dy) - (a.height() + b.height()) / 2
        if beside:                                  # leave from the sides that look at each other
            s = 1 if dx >= 0 else -1
            p1, p2 = QPointF(a.center().x() + s * a.width() / 2, a.center().y()), QPointF(b.center().x() - s * b.width() / 2, b.center().y())
            pull = QPointF(s * max(30.0, abs(p2.x() - p1.x()) * 0.45), 0)
        else:
            s = 1 if dy >= 0 else -1
            p1, p2 = QPointF(a.center().x(), a.center().y() + s * a.height() / 2), QPointF(b.center().x(), b.center().y() - s * b.height() / 2)
            pull = QPointF(0, s * max(30.0, abs(p2.y() - p1.y()) * 0.45))
        self.prepareGeometryChange()
        self.path = QPainterPath(p1)
        self.path.cubicTo(p1 + pull, p2 - pull, p2)
        self.ends = (p1, p2)
        self.update()

    def boundingRect(self) -> QRectF:
        return self.path.boundingRect().adjusted(-12, -12, 12, 12)

    def paint(self, p: QPainter, option, _=None):
        lod = max(option.levelOfDetailFromTransform(p.worldTransform()), 0.05)
        lit = self.map.selected in (self.a, self.b)
        p.setRenderHint(QPainter.Antialiasing)
        colour = QColor(theme.LINK if lit else theme.MUTED)
        p.setPen(QPen(colour, max(1.8, 1.3 / lod), Qt.DashLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawPath(self.path)
        p.setPen(QPen(colour, max(1.8, 1.3 / lod)))
        p.setBrush(QColor(theme.BG))
        for end in self.ends:
            p.drawEllipse(end, 4.5, 4.5)

    def contextMenuEvent(self, e):
        self.map.link_menu(self.a, self.b, e.screenPos())


class MapName(QGraphicsItem):
    """The name of the whole map, printed on the ground above the cards."""

    PX, H = 40, 58

    def __init__(self, map_):
        super().__init__()
        self.map, self.text, self.wide = map_, "", 0.0
        self.setZValue(-2)
        self.setCursor(Qt.IBeamCursor)
        self.setToolTip("Double-click to change the name of this map")

    def set_text(self, text: str):
        if text != self.text:
            self.prepareGeometryChange()
            self.text = text
            self.wide = QFontMetricsF(theme.font(self.PX, 700, display=True)).horizontalAdvance(text)
            self.update()

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.wide + 8, self.H)

    def paint(self, p: QPainter, option, _=None):
        p.setFont(theme.font(self.PX, 700, display=True))
        p.setPen(QColor(theme.TEXT))
        p.drawText(self.boundingRect(), Qt.AlignLeft | Qt.AlignVCenter, self.text)

    def mousePressEvent(self, e):
        e.accept()

    def mouseDoubleClickEvent(self, _):
        self.map.edit_map_name()
