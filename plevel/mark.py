"""Plevel's mark: a weed with an eye for a leaf.

"Plevel" is the Czech word for weed, the plant that comes up wherever it finds a crack. The
stem and the leaf make a P. The leaf is an eye, so the same drawing can show what the app is
doing: it reads, it looks around, it thinks with its lid half down, it blinks when it is done.

Everything is drawn on a 100 x 100 grid, from the 16 px tray icon to the store poster.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from . import motion

FOREST, MOSS, MINT, BONE, CRIMSON = "#06382D", "#0F5A47", "#63C2A4", "#DFE5DF", "#C01F2C"


def _leaf(cx: float, cy: float, w: float, h: float) -> QPainterPath:
    """An almond: a leaf, or an eye, depending on what is put in it."""
    p = QPainterPath(QPointF(cx - w / 2, cy))
    p.cubicTo(cx - w * 0.26, cy - h * 0.62, cx + w * 0.24, cy - h * 0.62, cx + w / 2, cy)
    p.cubicTo(cx + w * 0.24, cy + h * 0.60, cx - w * 0.26, cy + h * 0.60, cx - w / 2, cy)
    return p


def _lid_edge(cx: float, cy: float, w: float, h: float, lid: float) -> QPainterPath:
    """The lower edge of the upper lid: it slides from the top of the eye to the bottom."""
    bend = -0.62 + 1.16 * lid
    p = QPainterPath(QPointF(cx - w / 2, cy))
    p.cubicTo(cx - w * 0.26, cy + h * bend, cx + w * 0.24, cy + h * bend, cx + w / 2, cy)
    return p


def paint_mark(p: QPainter, box: QRectF, lid: float = 0.42, look: tuple[float, float] = (0.25, 0.1),
               sway: float = 0.0, small: bool | None = None, tile: bool = False, stem: str = CRIMSON) -> None:
    """Draw the weed into `box`.

    lid    0 wide open, 1 closed          look   where the pupil points, -1 to 1 each way
    sway   -1 to 1, a breath of wind      small  leave out the hairlines (automatic below 30 px)
    tile   put it on its green square"""
    small = box.width() < 30 if small is None else small
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(box.topLeft())
    p.scale(box.width() / 100, box.height() / 100)
    if tile:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(FOREST))
        square = QPainterPath()
        square.addRoundedRect(QRectF(0, 0, 100, 100), 23, 23)
        p.drawPath(square)
        p.setClipPath(square)                   # the stem comes up through the lower edge
        p.translate(*((4, 11) if small else (9, 12)))
        p.scale(*((0.95, 0.95) if small else (0.85, 0.85)))
    ink = QColor(FOREST)
    top = QPointF(27 + 2.0 * sway, 34)

    # stem
    line = QPainterPath(QPointF(28, 99))
    if tile:
        line = QPainterPath(QPointF(30, 118))
        line.lineTo(28, 99)
    line.cubicTo(22, 78, 31 + 2 * sway, 58, top.x(), top.y())
    p.setPen(QPen(QColor(stem), 12 if small else 9.5, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    p.drawPath(line)

    # the small leaf below: asleep
    if not small:
        p.save()
        p.translate(27, 77)
        p.rotate(-148 - 3 * sway)
        bud = _leaf(13, 0, 27, 15)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(MINT))
        p.drawPath(bud)
        shut = QPainterPath(QPointF(3, 0))
        shut.cubicTo(9, -3.4, 17, -3.4, 23, 0)
        p.setPen(QPen(ink, 1.9, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(shut)
        p.restore()

    # the big leaf: awake
    p.translate(top)
    p.rotate(-9 + 4 * sway)
    w, h = 72.0, 52.0
    cx, cy = w / 2 - 5, 0.0
    leaf = _leaf(cx, cy, w, h)
    p.setPen(QPen(ink, 9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))      # a dark rim holds it on any ground
    p.drawPath(leaf)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(BONE))
    p.drawPath(leaf)
    p.save()
    p.setClipPath(leaf, Qt.IntersectClip)
    # iris and pupil
    r = 14.2 if small else 13.2
    ix, iy = cx + look[0] * 15, cy + 2.5 + look[1] * 6
    p.setBrush(QColor(CRIMSON))
    p.drawEllipse(QPointF(ix, iy), r, r)
    p.setBrush(ink)
    p.drawEllipse(QPointF(ix, iy), r * 0.52, r * 0.52)
    if not small:
        p.setBrush(QColor(BONE))
        p.drawEllipse(QPointF(ix - r * 0.36, iy - r * 0.36), r * 0.2, r * 0.2)
    # upper lid
    edge = _lid_edge(cx, cy, w, h, max(0.0, min(1.0, lid)))
    cover = QPainterPath(edge)
    cover.lineTo(cx + w / 2, cy - h)
    cover.lineTo(cx - w / 2, cy - h)
    cover.closeSubpath()
    p.setBrush(QColor(MINT))
    p.drawPath(cover)
    if not small:                               # leaf veins, which are also the lashes
        p.setPen(QPen(ink, 1.5, Qt.SolidLine, Qt.RoundCap))
        for i in range(9):
            t = 0.12 + 0.095 * i
            a = edge.pointAtPercent(t)
            lean = (t - 0.5) * 1.1
            p.drawLine(a, QPointF(a.x() + 26 * math.sin(lean), a.y() - 26 * math.cos(lean)))
    p.restore()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(ink, 6.5 if small else 4.6, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(edge)
    p.restore()


class Mark(QWidget):
    """The living mark. `busy(kind)` keeps it moving while there is work; `settle()` lets it rest."""

    def __init__(self, size: int = 28, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.kind = ""
        self.lid, self.look, self.sway = 0.42, (0.25, 0.1), 0.0
        self._clock = QVariantAnimation(self)
        self._clock.setStartValue(0.0)
        self._clock.setEndValue(1.0)
        self._clock.setDuration(4200)
        self._clock.setLoopCount(-1)
        self._clock.valueChanged.connect(self._tick)
        self._calm = motion.Glide(self, 1.0, 520, QEasingCurve.OutCubic, changed=self._rest)
        self._from = (self.lid, self.look, self.sway)

    @staticmethod
    def pose(kind: str, t: float) -> tuple[float, tuple[float, float], float]:
        """(lid, look, sway) at time `t`, 0 to 1 through one loop."""
        turn = 2 * math.pi * t
        blink = max(0.0, 1 - abs(t - 0.93) / 0.035)
        if kind == "web":                       # looks left, right, far: searching
            stops = (-0.9, 0.9, 0.1, -0.5, 0.8)
            i = min(int(t * len(stops)), len(stops) - 1)
            k = min(1.0, (t * len(stops) - i) * 3.2)
            a = stops[i - 1]
            k = 1 - (1 - k) ** 3
            return max(0.16, blink), (a + (stops[i] - a) * k, -0.15), 0.35 * math.sin(turn)
        if kind == "read":                      # along a line in small jumps, then back
            line = (t * 3) % 1.0
            x = -0.85 + 1.7 * min(1.0, math.floor(line * 7) / 5.5) if line < 0.86 else 0.85 - 1.7 * (line - 0.86) / 0.14
            return max(0.34, blink), (x, 0.35), 0.0
        # thinking: lid half down, the pupil drifts upward
        return max(0.46 + 0.10 * math.sin(turn), blink), (0.45 * math.sin(turn), -0.55 + 0.2 * math.cos(turn)), 0.6 * math.sin(turn)

    def _tick(self, t):
        self.lid, self.look, self.sway = self.pose(self.kind, float(t))
        self.update()

    def _rest(self):
        k = self._calm.value
        a, (bx, by), c = self._from
        blink = max(0.0, 1 - abs(k - 0.45) / 0.3)
        self.lid = max(a + (0.42 - a) * k, blink)
        self.look = (bx + (0.25 - bx) * k, by + (0.1 - by) * k)
        self.sway = c * (1 - k)
        self.update()

    def busy(self, kind: str = "think"):
        self.kind = kind
        if self.isVisible() and not motion.reduced() and self._clock.state() != QVariantAnimation.Running:
            self._clock.start()

    def settle(self):
        if self.kind or self._clock.state() == QVariantAnimation.Running:
            self.kind = ""
            self._clock.stop()
            self.tip()

    def tip(self):
        """One blink, then rest."""
        self._from = (self.lid, self.look, self.sway)
        self._calm.jump(0.0)
        self._calm.to(1.0)

    def running(self) -> bool:
        return self._clock.state() == QVariantAnimation.Running

    def showEvent(self, e):
        super().showEvent(e)
        if self.kind:
            self.busy(self.kind)

    def hideEvent(self, e):
        self._clock.stop()
        super().hideEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        paint_mark(p, QRectF(self.rect()), self.lid, self.look, self.sway)


def tile_pixmap(px: int) -> QPixmap:
    """The app icon, drawn at exactly the size it is needed."""
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint_mark(p, QRectF(0, 0, px, px), tile=True, small=px < 40)
    p.end()
    return pm

