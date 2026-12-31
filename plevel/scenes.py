"""Small line drawings that move while something is going on. One pen, one red accent.

Each scene is a function of time (0 to 1, looping) on a 160 x 110 grid, so it can be drawn at
any size and any moment. They run at 30 pictures a second, only while there is work and only
while you can see them.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import motion, theme
from .art import trim
from .mark import Mark, _leaf, paint_mark

LOOP = {"web": 5.2, "read": 4.4, "plan": 3.6, "write": 3.4, "judge": 4.0, "file": 2.6, "load": 3.8, "think": 4.2}


def ease(k: float) -> float:
    k = max(0.0, min(1.0, k))
    return k * k * (3 - 2 * k)


def span(t: float, a: float, b: float) -> float:
    return ease((t - a) / max(b - a, 1e-6))


class Pen:
    """The painter with the two colours a scene may use."""

    def __init__(self, p: QPainter, ink: str, live: str, faint: str):
        self.p, self.ink, self.live, self.faint = p, QColor(ink), QColor(live), QColor(faint)

    def line(self, colour: QColor | None = None, width: float = 2.0):
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QPen(colour or self.ink, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def dot(self, at: QPointF, r: float = 4.0, colour: QColor | None = None):
        self.p.setPen(Qt.NoPen)
        self.p.setBrush(colour or self.live)
        self.p.drawEllipse(at, r, r)


def _web(d: Pen, t: float):
    """A globe turns; a signal circles it."""
    p, c, r = d.p, QPointF(80, 55), 36.0
    a = 2 * math.pi * t
    orbit = QPointF(c.x() + 62 * math.cos(a), c.y() + 15 * math.sin(a) - 14 * math.cos(a) * 0.5)
    behind = math.sin(a) < 0

    def ring(front: bool):
        path = QPainterPath()
        for i in range(33):
            b = math.pi * i / 32 + (0 if front else math.pi)
            q = QPointF(c.x() + 62 * math.cos(b), c.y() + 15 * math.sin(b) - 14 * math.cos(b) * 0.5)
            path.moveTo(q) if i == 0 else path.lineTo(q)
        d.line(d.faint, 1.6)
        p.drawPath(path)
    ring(False)
    if behind:
        d.dot(orbit, 4.6)
    p.setPen(Qt.NoPen)
    p.setBrush(d.paper)
    p.drawEllipse(c, r, r)
    d.line()
    p.drawEllipse(c, r, r)
    for k in range(4):                              # meridians on the visible half
        x = math.cos(((t * 2 + k / 4) % 1.0) * math.pi)
        p.drawArc(QRectF(c.x() - r * abs(x), c.y() - r, 2 * r * abs(x), 2 * r), (90 if x < 0 else -90) * 16, 180 * 16)
    for y in (-0.5, 0.0, 0.5):
        w = r * math.sqrt(1 - y * y)
        path = QPainterPath(QPointF(c.x() - w, c.y() + y * r))
        path.quadTo(c.x(), c.y() + y * r + 7, c.x() + w, c.y() + y * r)
        p.drawPath(path)
    ring(True)
    if not behind:
        d.dot(orbit, 5.4)


def _read(d: Pen, t: float):
    """Lines on a page are read one after another, then the page turns."""
    p = d.p
    turn = span(t, 0.88, 1.0)
    d.line(d.faint)
    p.drawRoundedRect(QRectF(50, 10, 66, 90), 4, 4)         # the next page, waiting
    p.save()
    p.translate(44 - 46 * turn, 6)
    p.setOpacity(1 - turn)
    p.setPen(Qt.NoPen)
    p.setBrush(d.paper)
    p.drawRoundedRect(QRectF(0, 0, 66, 90), 4, 4)
    d.line()
    p.drawRoundedRect(QRectF(0, 0, 66, 90), 4, 4)
    widths = (30, 44, 40, 46, 34, 42)
    for i, w in enumerate(widths):
        y = 16 + i * 12.5
        d.line(d.faint, 2.4)
        p.drawLine(QPointF(10, y), QPointF(10 + w, y))
        k = max(0.0, min(1.0, (t / 0.86 - i / 6) * 6))
        if k > 0:
            d.line(d.ink, 2.4)
            p.drawLine(QPointF(10, y), QPointF(10 + w * k, y))
        if 0 < k < 1:
            d.dot(QPointF(10 + w * k, y), 4.4)
    p.restore()


def _plan(d: Pen, t: float):
    """One line becomes three."""
    p = d.p
    out = 1 - span(t, 0.88, 1.0)
    p.setOpacity(out)
    d.line(width=2.4)
    stem = QPainterPath(QPointF(80, 104))
    stem.cubicTo(76, 86, 82, 74, 80, 60)
    p.drawPath(trim(stem, span(t, 0.0, 0.28)))
    for i, (x, y) in enumerate(((36, 26), (82, 12), (124, 30))):
        a = 0.24 + i * 0.09
        b = QPainterPath(QPointF(80, 62))
        b.cubicTo(80, 44, (80 + x) / 2, (62 + y) / 2, x, y + 6)
        d.line(width=2.0)
        p.drawPath(trim(b, span(t, a, a + 0.28)))
        k = span(t, a + 0.22, a + 0.4)
        if k > 0:
            d.line(d.live, 2.2)
            p.drawEllipse(QPointF(x, y), 6 * k, 6 * k)
    d.dot(QPointF(80, 104), 3.4, d.ink)


def _write(d: Pen, t: float):
    """Handwriting fills the lines; the red point is the pen."""
    p = d.p
    out = 1 - span(t, 0.92, 1.0)
    for i in range(3):
        y = 26 + i * 29
        d.line(d.faint, 1.4)
        p.drawLine(QPointF(22, y + 9), QPointF(138, y + 9))
        k = max(0.0, min(1.0, (t / 0.9 - i / 3) * 3))
        if k <= 0:
            continue
        end, path = 24 + (110 if i < 2 else 66) * k, QPainterPath(QPointF(24, y))
        x = 24.0
        while x < end:
            x = min(x + 2.0, end)
            h = 8.0 * math.sin(x * 0.42 + i) * (0.55 + 0.45 * math.sin(x * 0.11 + i * 2)) * (0 if math.sin(x * 0.17 + i * 1.7) > 0.86 else 1)
            path.lineTo(x, y + h)
        p.setOpacity(out)
        d.line(width=2.1)
        p.drawPath(path)
        if 0 < k < 1:
            d.dot(path.currentPosition(), 4.6)
        p.setOpacity(1.0)


def _judge(d: Pen, t: float):
    """Two leaves on a balance."""
    p = d.p
    tilt = math.sin(2 * math.pi * t) * 11 * (0.6 + 0.4 * math.cos(2 * math.pi * t * 0.5))
    d.line(width=2.2)
    p.drawLine(QPointF(80, 26), QPointF(80, 98))
    p.drawLine(QPointF(60, 100), QPointF(100, 100))
    a = math.radians(tilt)
    for side in (-1, 1):
        end = QPointF(80 + side * 46 * math.cos(a), 28 + side * 46 * math.sin(a))
        d.line(width=2.2)
        p.drawLine(QPointF(80, 28), end)
        d.line(width=1.6)
        p.drawLine(end, end + QPointF(-14, 30))
        p.drawLine(end, end + QPointF(14, 30))
        d.line(width=2.2)
        dish = QPainterPath(end + QPointF(-19, 30))
        dish.quadTo(end + QPointF(0, 42), end + QPointF(19, 30))
        p.drawPath(dish)
        d.line(d.live if side * tilt > 0 else d.ink, 2.0)
        p.drawPath(_leaf(end.x(), end.y() + 24, 22, 13))
    d.dot(QPointF(80, 26), 4, d.ink)


def _file(d: Pen, t: float):
    """A sheet draws itself and gets its tick."""
    p = d.p
    p.setOpacity(1 - span(t, 0.9, 1.0))
    sheet = QPainterPath(QPointF(48, 100))
    for x, y in ((48, 10), (94, 10), (112, 28), (112, 100), (48, 100)):
        sheet.lineTo(x, y)
    d.line(width=2.2)
    p.drawPath(trim(sheet, span(t, 0.0, 0.5), 60))
    fold = QPainterPath(QPointF(94, 10))
    fold.lineTo(94, 28)
    fold.lineTo(112, 28)
    p.drawPath(trim(fold, span(t, 0.4, 0.58)))
    tick = QPainterPath(QPointF(64, 64))
    tick.lineTo(76, 76)
    tick.lineTo(97, 50)
    d.line(d.live, 3.2)
    if t > 0.56:
        p.drawPath(trim(tick, span(t, 0.56, 0.76)))


def _load(d: Pen, t: float):
    """A seed in the ground opens: the model is waking up."""
    p = d.p
    p.setOpacity(1 - span(t, 0.92, 1.0))
    d.line(width=2.0)
    ground = QPainterPath(QPointF(24, 74))
    for x, y in ((52, 76), (70, 71), (80, 76), (92, 72), (112, 77), (138, 74)):
        ground.lineTo(x, y)
    p.drawPath(ground)
    d.line(width=2.0)
    p.drawPath(_leaf(80, 92, 20, 15))
    k = span(t, 0.12, 0.6)
    stem = QPainterPath(QPointF(80, 86))
    stem.cubicTo(76, 66, 86, 48, 80, 28)
    d.line(d.live, 3.0)
    if k > 0:
        p.drawPath(trim(stem, k))
    for side, at in ((1, 0.5), (-1, 0.6)):
        u = span(t, at, at + 0.26)
        if u > 0:
            p.save()
            p.translate(80, 30 if side > 0 else 48)
            p.rotate(-28 if side > 0 else -150)
            p.scale(u, u)
            d.line(width=2.0)
            p.setBrush(d.paper)
            p.drawPath(_leaf(17, 0, 32, 20))
            p.drawLine(QPointF(4, 0), QPointF(26, 0))
            p.restore()


SCENES = {"web": _web, "read": _read, "plan": _plan, "write": _write, "judge": _judge, "file": _file, "load": _load}


def paint_scene(p: QPainter, kind: str, t: float, box: QRectF, ground: str = "BG"):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    scale = min(box.width() / 160, box.height() / 110)
    p.translate(box.center().x() - 80 * scale, box.center().y() - 55 * scale)
    p.scale(scale, scale)
    if kind in SCENES:
        d = Pen(p, theme.TEXT, theme.LIVE, theme.SUBTLE)
        d.paper = QColor(ground if ground.startswith("#") else getattr(theme, ground))
        SCENES[kind](d, t % 1.0)
    else:                                           # thinking is the mark itself
        lid, look, sway = Mark.pose("think", t % 1.0)
        paint_mark(p, QRectF(27, 2, 106, 106), lid, look, sway)
    p.restore()


class Scene(QWidget):
    """Plays one scene. Changing `kind` fades from the old drawing to the new one."""

    def __init__(self, w: int = 128, h: int = 88, ground: str = "BG", parent=None):
        super().__init__(parent)
        self.setFixedSize(w, h)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.ground = ground
        self.kind, self.old = "think", ""
        self.t = 0.0
        self.mix = motion.Glide(self, 1.0, 320)
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self.playing = False

    def sizeHint(self) -> QSize:
        return self.size()

    def play(self, kind: str):
        if kind != self.kind:
            self.old, self.kind, self.t = self.kind, kind, 0.0
            self.mix.jump(0.0)
            self.mix.to(1.0)
        self.playing = True
        if motion.reduced():
            self.t = 0.55                           # a still picture from the middle of the scene
            self.update()
        elif self.isVisible() and not self._timer.isActive():
            self._timer.start()

    def stop(self):
        self.playing = False
        self._timer.stop()

    def _tick(self):
        self.t = (self.t + 0.033 / LOOP.get(self.kind, 4.0)) % 1.0
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        if self.playing:
            self.play(self.kind)

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        k = self.mix.value
        r = QRectF(self.rect())
        if k < 1 and self.old:
            p.setOpacity(1 - k)
            paint_scene(p, self.old, 0.5, r, self.ground)
        p.setOpacity(k)
        paint_scene(p, self.kind, self.t, r, self.ground)


class Vine(QWidget):
    """The progress bar: a line that grows from left to right and puts out a leaf for every
    step that is finished."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(26)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.value = motion.Glide(self, 0.0, 500, step=0.001)
        self.leaves: list[tuple[float, motion.Glide]] = []

    def reset(self):
        self.value.jump(0.0)
        self.leaves.clear()

    def set(self, share: float):
        self.value.to(max(0.0, min(1.0, share)))

    def leaf(self):
        at = max(0.03, min(0.985, self.value.target))
        if self.leaves and at - self.leaves[-1][0] < 0.028:
            at = min(0.985, self.leaves[-1][0] + 0.028)
        g = motion.Glide(self, 0.0, 460)
        self.leaves.append((at, g))
        g.to(1.0)

    @staticmethod
    def wave(x: float) -> float:
        return 1.6 * math.sin(x * 0.055) + 0.8 * math.sin(x * 0.021 + 1)

    @classmethod
    def _path(cls, x0: float, y: float, a: float, b: float) -> QPainterPath:
        out = QPainterPath(QPointF(x0 + a, y + cls.wave(a)))
        x = a
        while x < b:
            x = min(x + 4, b)
            out.lineTo(x0 + x, y + cls.wave(x))
        return out

    @classmethod
    def line(cls, p: QPainter, x: float, y: float, w: float, share: float, dash: bool = False):
        """The line alone, for places that are too small for a widget. `dash`: a short piece that
        travels along, for work with no number of its own."""
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(theme.BORDER), 2, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(cls._path(x, y, 0, w))
        a, b = (max(0.0, share * 1.3 - 0.3) * w, min(1.0, share * 1.3) * w) if dash else (0.0, share * w)
        if b - a > 1:
            p.setPen(QPen(QColor(theme.LIVE), 3, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(cls._path(x, y, a, b))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, mid = self.width() - 8, self.height() / 2
        self.line(p, 4, mid, w, self.value.value)
        for i, (at, g) in enumerate(self.leaves):
            x = min(at, max(self.value.value, 0.0)) * w
            p.save()
            p.translate(4 + x, mid + self.wave(x))
            p.rotate(-38 if i % 2 == 0 else 38)
            p.scale(g.value, g.value)
            p.setPen(QPen(QColor(theme.LIVE), 1.6))
            p.setBrush(QColor(theme.LINK))
            p.drawPath(_leaf(8.5, 0, 16, 9.5))
            p.restore()
