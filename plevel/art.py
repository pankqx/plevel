"""The poster plant: the mark, grown up. One stem, many branches, an eye on each.

It is drawn, not loaded, so it can grow on the welcome page, follow the theme and be printed at
any size. `tools/make_art.py` uses the same code for the icons and the store pictures.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import motion
from .mark import BONE, CRIMSON, FOREST, MINT, _leaf, _lid_edge


@lru_cache(maxsize=16)
def grain(colour: str, amount: int = 2600, seed: int = 7, size: int = 256) -> QPixmap:
    """A tile of printing-ink specks that repeats without a seam."""
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(colour))
    rnd = random.Random(seed)
    for _ in range(amount):
        # specks gather in drifts, the way real grain does
        x, y = rnd.randrange(size), rnd.randrange(size)
        if math.sin(x * 2 * math.pi / size * 2) + math.sin(y * 2 * math.pi / size * 3 + 1.3) + rnd.gauss(0, 1.1) < 0.2:
            continue
        w, h = rnd.choice(((1, 1), (2, 1), (1, 2), (2, 2), (3, 1)))
        p.setOpacity(rnd.uniform(0.35, 1.0))
        p.drawRect(x, y, w, h)
        if x + w > size:
            p.drawRect(x - size, y, w, h)
        if y + h > size:
            p.drawRect(x, y - size, w, h)
    p.end()
    return QPixmap.fromImage(img)


@dataclass
class Eye:
    x: float
    y: float
    size: float
    turn: float                 # degrees
    lid: float
    look: tuple[float, float]
    skin: str = BONE            # the white of the eye
    cover: str = MINT           # its lid
    iris: str = CRIMSON
    lashes: int = 9
    born: float = 0.6           # when it opens, while the plant grows from 0 to 1


@dataclass
class Branch:
    points: tuple               # start, control, control, end
    width: float
    colour: str = CRIMSON
    begin: float = 0.0
    end: float = 0.6


# The plant on a 600 x 760 sheet. The crack in the ground is at y = 640.
BRANCHES = (
    Branch(((300, 640), (276, 540), (330, 430), (296, 300)), 25, begin=0.0, end=0.46),
    Branch(((297, 306), (286, 252), (262, 214), (214, 176)), 23, begin=0.44, end=0.62),
    Branch(((303, 356), (330, 306), (372, 280), (402, 236)), 15, begin=0.34, end=0.58),
    Branch(((299, 470), (250, 440), (210, 420), (170, 402)), 14, begin=0.24, end=0.48),
    Branch(((303, 520), (350, 486), (392, 470), (428, 462)), 12, begin=0.2, end=0.44),
)
EYES = (
    Eye(196, 152, 236, -14, 0.40, (0.35, 0.15), born=0.60),
    Eye(446, 206, 168, 12, 0.62, (-0.6, 0.3), skin=MINT, cover=CRIMSON, iris=FOREST, lashes=7, born=0.56),
    Eye(122, 392, 132, -8, 1.0, (0, 0), skin=MINT, cover=MINT, lashes=8, born=0.46),
    Eye(478, 452, 118, 8, 0.2, (0.1, -0.5), born=0.42),
)
ROOTS = (
    ((300, 640), (290, 690), (236, 700), (170, 742)), ((300, 640), (300, 690), (292, 712), (286, 756)),
    ((300, 640), (316, 690), (372, 696), (438, 738)), ((300, 640), (270, 672), (190, 668), (92, 690)),
    ((300, 640), (336, 670), (420, 664), (520, 684)),
)


def _curve(pts) -> QPainterPath:
    a, b, c, d = (QPointF(*q) for q in pts)
    p = QPainterPath(a)
    p.cubicTo(b, c, d)
    return p


def trim(path: QPainterPath, k: float, steps: int = 28) -> QPainterPath:
    """The first part of a path, so that a line can draw itself."""
    if k >= 1:
        return path
    out = QPainterPath(path.pointAtPercent(0))
    n = max(1, int(steps * k))
    for i in range(1, n + 1):
        out.lineTo(path.pointAtPercent(path.percentAtLength(path.length() * k * i / n)))
    return out


def _span(t: float, a: float, b: float) -> float:
    k = max(0.0, min(1.0, (t - a) / max(b - a, 1e-6)))
    return 1 - (1 - k) ** 3


def paint_eye(p: QPainter, e: Eye, ink: QColor, k: float, blink: float, shift: tuple[float, float], specks: bool):
    """`k` is how far the leaf has unfolded."""
    p.save()
    p.translate(e.x, e.y)
    p.rotate(e.turn)
    p.scale(k, k)
    w, h = e.size, e.size * 0.70
    leaf = _leaf(0, 0, w, h)
    rim = max(3.0, e.size * 0.045)
    p.setPen(QPen(ink, rim * 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(ink)
    p.drawPath(leaf)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(e.skin))
    p.drawPath(leaf)
    p.save()
    p.setClipPath(leaf, Qt.IntersectClip)
    lid = max(e.lid, blink)
    if e.lid < 1:
        r = h * 0.27
        at = QPointF((e.look[0] + shift[0]) * w * 0.2, h * 0.05 + (e.look[1] + shift[1]) * h * 0.12)
        p.setBrush(QColor(e.iris))
        p.drawEllipse(at, r, r)
        if specks:
            p.setBrush(QBrush(grain(FOREST, 1800, 11)))
            p.drawEllipse(at, r, r)
        p.setBrush(QColor(FOREST if e.iris != FOREST else BONE))
        p.drawEllipse(at, r * 0.5, r * 0.5)
        if e.iris != FOREST:
            p.setBrush(QColor(BONE))
            p.drawEllipse(at + QPointF(-r * 0.36, -r * 0.36), r * 0.19, r * 0.19)
    edge = _lid_edge(0, 0, w, h, lid)
    cover = QPainterPath(edge)
    cover.lineTo(w / 2, -h)
    cover.lineTo(-w / 2, -h)
    cover.closeSubpath()
    p.setBrush(QColor(e.cover))
    p.drawPath(cover)
    if specks:
        p.setBrush(QBrush(grain(FOREST, 2600, 5)))
        p.drawPath(cover)
    p.setPen(QPen(ink, max(1.4, e.size * 0.0115), Qt.SolidLine, Qt.RoundCap))
    for i in range(e.lashes):
        t = 0.1 + 0.8 * i / max(1, e.lashes - 1)
        a = edge.pointAtPercent(t)
        lean = (t - 0.5) * 1.15
        p.drawLine(a, QPointF(a.x() + h * 0.56 * math.sin(lean), a.y() - h * 0.56 * math.cos(lean)))
    p.restore()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(ink, rim, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(edge)
    if e.lid >= 1:                              # asleep: short lashes under the closed lid
        p.setPen(QPen(ink, max(1.2, e.size * 0.011), Qt.SolidLine, Qt.RoundCap))
        for i in range(9):
            a = edge.pointAtPercent(0.12 + 0.095 * i)
            p.drawLine(a, a + QPointF((i - 4) * e.size * 0.008, e.size * 0.075))
    p.restore()


def paint_plant(p: QPainter, box: QRectF, grow: float = 1.0, ink: str = FOREST, line: str = "",
                blink: float = 0.0, shift: tuple[float, float] = (0.0, 0.0), specks: bool = True, roots: bool = True):
    """Fit the plant into `box`. `line` is the colour of the ground and the roots."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    scale = min(box.width() / 600, box.height() / 760)
    p.translate(box.center().x() - 300 * scale, box.bottom() - 760 * scale)
    p.scale(scale, scale)
    dark = QColor(ink)
    if roots:                                   # thin line art below, solid shapes above
        pen = QPen(QColor(line or ink), 2.2, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        g = _span(grow, 0.0, 0.35)
        crack = QPainterPath(QPointF(300, 640))
        for x, y in ((258, 645), (214, 636), (150, 643), (60, 640)):
            crack.lineTo(x, y)
        right = QPainterPath(QPointF(300, 640))
        for x, y in ((340, 635), (392, 644), (460, 637), (548, 641)):
            right.lineTo(x, y)
        p.drawPath(trim(crack, g))
        p.drawPath(trim(right, g))
        g = _span(grow, 0.1, 0.7)
        for pts in ROOTS:
            path = _curve(pts)
            p.drawPath(trim(path, g))
            if g > 0.96:                        # each root ends in a small open ring, like a node
                p.drawEllipse(path.pointAtPercent(1), 5, 5)
    for b in BRANCHES:
        k = _span(grow, b.begin, b.end)
        if k <= 0:
            continue
        path = trim(_curve(b.points), k)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(b.colour), b.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        if specks:
            p.setPen(QPen(QBrush(grain(FOREST, 3600, 3)), b.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
    for e in EYES:
        k = _span(grow, e.born, e.born + 0.3)
        if k > 0.01:
            paint_eye(p, e, dark, k, blink, shift, specks)
    p.restore()


class Plant(QWidget):
    """The plant on the welcome page. It grows once, then only blinks when you come near."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.grow = motion.Glide(self, 1.0, 2100, QEasingCurve.OutQuad)
        self.shift = (0.0, 0.0)
        self._blink = 0.0
        self._wink = QVariantAnimation(self)
        self._wink.setDuration(420)
        self._wink.setStartValue(0.0)
        self._wink.setKeyValueAt(0.45, 1.0)
        self._wink.setEndValue(0.0)
        self._wink.valueChanged.connect(self._set_blink)

    def _set_blink(self, v):
        self._blink = float(v)
        self.update()

    def play(self):
        self.grow.jump(0.0)
        self.grow.to(1.0)

    def look_at(self, pos: QPointF):
        """The eyes follow the pointer, a little."""
        c = QPointF(self.width() * 0.5, self.height() * 0.35)
        self.shift = tuple(max(-0.7, min(0.7, v)) for v in ((pos.x() - c.x()) / max(1, self.width()) * 1.1,
                                                            (pos.y() - c.y()) / max(1, self.height()) * 1.1))
        self.update()

    def mouseMoveEvent(self, e):
        self.look_at(e.position())
        super().mouseMoveEvent(e)

    def mousePressEvent(self, e):
        if not motion.reduced():
            self._wink.start()

    def paintEvent(self, _):
        from . import theme
        p = QPainter(self)
        paint_plant(p, QRectF(self.rect()).adjusted(8, 8, -8, -8), self.grow.value,
                    line=theme.SUBTLE, blink=self._blink, shift=self.shift)
