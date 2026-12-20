"""Hand-painted instruments: the level mark, liquid tiles, meters and graphs.

Each one eases to a new reading with `motion.Glide` and then goes still.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import motion, theme


def _painter(w: QWidget) -> QPainter:
    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    return p


def _elide(p: QPainter, text: str, width: float) -> str:
    return QFontMetricsF(p.font()).elidedText(text, Qt.ElideRight, width)


# ------------------------------------------------------------- level mark
class Vial(QWidget):
    """Plevel's mark: the glass tube of a spirit level.

    `busy()` lets the bubble drift from side to side while the model thinks; `settle()`
    brings it to rest between the lines."""

    def __init__(self, height: int = 22, parent=None):
        super().__init__(parent)
        self.setFixedSize(round(height * 2.3), height)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._busy = False
        self._phase = QVariantAnimation(self)
        self._phase.setStartValue(0.0)
        self._phase.setEndValue(2 * math.pi)
        self._phase.setDuration(1900)
        self._phase.setLoopCount(-1)
        self._phase.valueChanged.connect(self._drift)
        self._rest = motion.Glide(self, 0.0, 1100, QEasingCurve.OutElastic)

    def _drift(self, a):
        self._rest.value = self._rest.target = math.sin(a) * 0.82
        self.update()

    def busy(self):
        self._busy = True
        if self.isVisible() and not motion.reduced():
            self._phase.start()

    def settle(self):
        self._busy = False
        self._phase.stop()
        self._rest.to(0.0)

    def tip(self):
        """Knock the level once, so the bubble swings back to the middle."""
        if motion.reduced():
            return
        self._rest.value = self._rest.target = -0.95
        self._rest.to(0.0)

    def showEvent(self, e):
        super().showEvent(e)
        if self._busy:
            self.busy()

    def hideEvent(self, e):
        self._phase.stop()
        super().hideEvent(e)

    def paintEvent(self, _):
        p = _painter(self)
        w, h = self.width(), self.height()
        r = QRectF(0, 0, w, h)
        tube = QPainterPath()
        tube.addRoundedRect(r, h / 2, h / 2)
        p.fillPath(tube, QColor(theme.VIAL))
        bubble_w, bubble_h = h * 0.74, h * 0.5
        x = w / 2 + self._rest.value * (w / 2 - bubble_w / 2 - h * 0.16)
        bubble = QRectF(x - bubble_w / 2, h * 0.22, bubble_w, bubble_h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(bubble, bubble_h / 2, bubble_h / 2)
        # the two lines the bubble should sit between
        gap = bubble_w / 2 + h * 0.16
        p.setPen(QPen(QColor(theme.VIAL_EDGE), max(1.5, h * 0.08)))
        for sx in (-gap, gap):
            p.drawLine(QPointF(w / 2 + sx, h * 0.0), QPointF(w / 2 + sx, h))


# ---------------------------------------------------------- sidebar meter
class Meter(QWidget):
    """One line of the sidebar monitor: name, reading and a slim bar."""

    def __init__(self, key: str, name: str, parent=None):
        super().__init__(parent)
        self.key, self.name, self.value_text = key, name, ""
        self.hot = False
        self.setFixedHeight(34)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.level = motion.Glide(self, 0.0, motion.SLOW, step=0.25)

    def set(self, pct: float, value_text: str, hot: bool = False):
        if (value_text, hot) != (self.value_text, self.hot):
            self.value_text, self.hot = value_text, hot
            self.update()
        self.level.to(max(0.0, min(100.0, pct)))

    def text(self) -> str:
        return f"{self.name} {self.value_text}"

    def paintEvent(self, _):
        p = _painter(self)
        w = self.width()
        p.setFont(theme.font(13, 500))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(0, 2, w, 18), Qt.AlignLeft | Qt.AlignVCenter, self.name)
        p.setFont(theme.font(13, 600 if self.hot else 400))
        p.setPen(QColor(theme.DANGER if self.hot else theme.MUTED))
        p.drawText(QRectF(0, 2, w, 18), Qt.AlignRight | Qt.AlignVCenter, self.value_text)
        track = QRectF(0, 23, w, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.SURFACE3))
        p.drawRoundedRect(track, 3, 3)
        fill = w * self.level.value / 100
        if fill > 0.5:
            p.setBrush(QColor(theme.stat(self.key)))
            p.drawRoundedRect(QRectF(0, 23, max(6.0, fill), 6), 3, 3)


# ------------------------------------------------------------ liquid tile
class LevelTile(QWidget):
    """A tank that fills to the current reading.

    The words are drawn twice, once in the ink for the empty part and once in the ink for
    the liquid, each clipped to its own area. That keeps them readable at any level."""

    def __init__(self, key: str, name: str, parent=None):
        super().__init__(parent)
        self.key, self.name = key, name
        self.big, self.detail, self.warn = "", "", ""
        self.setFixedHeight(172)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.level = motion.Glide(self, 0.0, 900, QEasingCurve.OutCubic, step=0.4)
        self._slosh = motion.Glide(self, 0.0, 1400, QEasingCurve.OutQuad, step=0.03)
        self._size = 0.0

    def set(self, pct: float | None, big: str, detail: str, warn: str = ""):
        self.big, self.detail, self.warn = big, detail, warn
        pct = max(0.0, min(100.0, pct or 0.0))
        moved = abs(pct - self.level.target)
        if moved >= 8:                         # small changes shouldn't make waves
            self._size = min(7.0, 1.5 + moved * 0.16)
            self._slosh.value = self._slosh.target = 1.0
            self._slosh.to(0.0)
        self.level.to(pct)
        self.setAccessibleName(f"{self.name} {big}, {detail}")
        self.update()

    def paintEvent(self, _):
        p = _painter(self)
        w, h = self.width(), self.height()
        box = QPainterPath()
        box.addRoundedRect(QRectF(0, 0, w, h), theme.R_LG, theme.R_LG)
        p.fillPath(box, QColor(theme.stat(self.key, soft=True)))

        top = h - h * self.level.value / 100
        energy = self._slosh.value
        amp, shift = self._size * energy, (1 - energy) * 9
        liquid = QPainterPath(QPointF(0, h))
        for i in range(0, 41):
            x = w * i / 40
            liquid.lineTo(x, top + amp * math.sin(x / w * 2 * math.pi * 1.25 + shift))
        liquid.lineTo(w, h)
        liquid.closeSubpath()
        liquid = liquid.intersected(box)
        if self.level.value > 0.2:
            p.fillPath(liquid, QColor(theme.stat(self.key)))

        self._words(p, theme.TEXT, theme.MUTED if not self.warn else theme.TEXT)
        if self.level.value > 0.2:
            ink = theme.ON_STAT[self.key.upper()]
            p.setClipPath(liquid)
            p.fillPath(liquid, QColor(theme.stat(self.key)))
            self._words(p, ink, ink)

    def _words(self, p: QPainter, strong: str, soft: str):
        w, h = self.width(), self.height()
        p.setPen(QColor(strong))
        p.setFont(theme.font(14, 600))
        p.drawText(QRectF(18, 14, w - 36, 20), Qt.AlignLeft | Qt.AlignVCenter, self.name)
        if self.warn:
            p.drawText(QRectF(18, 14, w - 36, 20), Qt.AlignRight | Qt.AlignVCenter, self.warn)
        p.setFont(theme.font(44, display=True))
        p.drawText(QRectF(17, h - 90, w - 30, 50), Qt.AlignLeft | Qt.AlignVCenter, self.big)
        p.setPen(QColor(soft))
        p.setFont(theme.font(13, 500))
        p.drawText(QRectF(18, h - 36, w - 30, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   _elide(p, self.detail, w - 30))


# ------------------------------------------------------------- line graph
class LineGraph(QWidget):
    """Lines over time, with a crosshair that reads out values under the pointer.

    `lines` is a list of (name, colour key, points) with points as (time, value).
    With `window` seconds the graph scrolls; without it, it stretches to fit the data."""

    LEFT, RIGHT, TOP, BOTTOM = 40, 8, 8, 24

    def __init__(self, unit: str = "%", window: float | None = 120, top: float | None = 100,
                 empty: str = "Collecting readings", parent=None):
        super().__init__(parent)
        self.unit, self.window_s, self.fixed_top, self.empty = unit, window, top, empty
        self.lines: list[tuple[str, str, list]] = []
        self.setFixedHeight(184)
        self.setMouseTracking(True)
        # half a pixel of sliding is the smallest step worth painting
        self._now = motion.Glide(self, 0.0, motion.SLOW, QEasingCurve.OutCubic,
                                 step=(window or 20) / 900)
        self._base = time.time()       # keep animated numbers small and precise
        self._top = motion.Glide(self, top or 10.0, motion.NORMAL)
        self._mouse: float | None = None

    def set_lines(self, lines: list[tuple[str, str, list]]):
        self.lines = [(n, c, list(pts)) for n, c, pts in lines if pts]
        if self.lines:
            newest = max(pts[-1][0] for _, _, pts in self.lines) - self._base
            if self._now.target == 0.0:
                self._now.jump(newest)
            else:
                self._now.to(newest)
            if self.fixed_top is None:
                peak = max(v for _, _, pts in self.lines for _, v in pts)
                self._top.to(_nice_top(peak))
        self.update()

    def _span(self) -> tuple[float, float]:
        """Start and end of the visible time, in seconds since self._base."""
        end = self._now.value
        if self.window_s:
            return end - self.window_s, end
        start = min(pts[0][0] for _, _, pts in self.lines) - self._base
        return start, max(end, start + 0.5)

    def mouseMoveEvent(self, e):
        self._mouse = e.position().x()
        self.update()

    def leaveEvent(self, e):
        self._mouse = None
        self.update()

    def paintEvent(self, _):
        p = _painter(self)
        w, h = self.width(), self.height()
        plot = QRectF(self.LEFT, self.TOP, w - self.LEFT - self.RIGHT, h - self.TOP - self.BOTTOM)
        top = max(self._top.value, 1e-6)

        p.setFont(theme.font(12))
        for frac in (0, 0.5, 1):
            y = plot.bottom() - plot.height() * frac
            p.setPen(QPen(QColor(theme.BORDER), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y - 9, self.LEFT - 8, 18), Qt.AlignRight | Qt.AlignVCenter,
                       f"{top * frac:.0f}{self.unit if self.unit == '%' else ''}")
        if not self.lines:
            p.setFont(theme.font(13))
            p.drawText(plot, Qt.AlignCenter, self.empty)
            return

        start, end = self._span()
        left = f"{self.window_s / 60:.0f} min ago" if self.window_s else "Start"
        right = "Now" if self.window_s else f"{end - start:.0f} s"
        foot = QRectF(plot.left(), plot.bottom() + 5, plot.width(), 18)
        p.drawText(foot, Qt.AlignLeft | Qt.AlignVCenter, left)
        p.drawText(foot, Qt.AlignRight | Qt.AlignVCenter, right)

        def at(t: float, v: float) -> QPointF:
            return QPointF(plot.left() + (t - self._base - start) / (end - start) * plot.width(),
                           plot.bottom() - min(v / top, 1.0) * plot.height())

        p.save()
        p.setClipRect(plot.adjusted(0, -3, 3, 3))
        for _, key, pts in self.lines:
            colour = QColor(theme.stat(key) if key else theme.ACCENT)
            path = _smooth([at(t, v) for t, v in pts])
            if len(self.lines) == 1 and len(pts) > 1:
                area = QPainterPath(path)
                area.lineTo(at(pts[-1][0], 0))
                area.lineTo(at(pts[0][0], 0))
                area.closeSubpath()
                tint = QColor(colour)
                tint.setAlpha(38)
                p.fillPath(area, tint)
            p.setPen(QPen(colour, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
            p.setPen(QPen(QColor(theme.BG), 2))
            p.setBrush(colour)
            p.drawEllipse(at(*pts[-1]) - QPointF(4, 0), 5, 5)
            p.setBrush(Qt.NoBrush)
        p.restore()
        if self._mouse is not None and plot.left() <= self._mouse <= plot.right():
            self._readout(p, plot, start, end, at)

    def _readout(self, p, plot, start, end, at):
        t = self._base + start + (self._mouse - plot.left()) / plot.width() * (end - start)
        rows, snapped = [], None
        for name, key, pts in self.lines:
            near = min(pts, key=lambda pt: abs(pt[0] - t))
            snapped = snapped or near[0]
            rows.append((name, key, near))
        x = max(plot.left(), min(plot.right(), at(snapped, 0).x()))
        p.setPen(QPen(QColor(theme.MUTED), 1))
        p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        for _, key, pt in rows:
            p.setPen(QPen(QColor(theme.BG), 2))
            p.setBrush(QColor(theme.stat(key) if key else theme.ACCENT))
            p.drawEllipse(at(*pt), 5, 5)
        p.setFont(theme.font(12, 500))
        fm = QFontMetricsF(p.font())
        unit = self.unit if self.unit == "%" else f" {self.unit}"
        texts = [f"{n}  {pt[1]:.0f}{unit}" for n, _, pt in rows]
        box_w = max(fm.horizontalAdvance(s) for s in texts) + 34
        box_h = 12 + 18 * len(texts)
        bx = x + 12 if x + 12 + box_w < plot.right() else x - 12 - box_w
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.TEXT))
        p.drawRoundedRect(QRectF(bx, plot.top() + 4, box_w, box_h), theme.R_SM, theme.R_SM)
        for i, ((_, key, _), s) in enumerate(zip(rows, texts)):
            y = plot.top() + 10 + 18 * i
            p.setBrush(QColor(theme.stat(key) if key else theme.ACCENT))
            p.drawEllipse(QPointF(bx + 13, y + 9), 4, 4)
            p.setPen(QColor(theme.BG))
            p.drawText(QRectF(bx + 24, y, box_w, 18), Qt.AlignLeft | Qt.AlignVCenter, s)
            p.setPen(Qt.NoPen)


def _nice_top(peak: float) -> float:
    """Round an axis up to a friendly number: 7 -> 10, 23 -> 40, 61 -> 80."""
    for step in (10, 20, 40, 60, 80, 100, 160, 200, 300, 400, 600, 1000):
        if peak * 1.1 <= step:
            return step
    return math.ceil(peak / 1000) * 1000


def _smooth(pts: list[QPointF]) -> QPainterPath:
    """A curve through every point that never rises above or dips below the real data."""
    path = QPainterPath(pts[0])
    for a, b in zip(pts, pts[1:]):
        mid = (a.x() + b.x()) / 2
        path.cubicTo(QPointF(mid, a.y()), QPointF(mid, b.y()), b)
    return path


# -------------------------------------------------------------- cpu cores
class CoreBars(QWidget):
    """One column per processor thread."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(184)
        self.setMouseTracking(True)
        self._from: list[float] = []
        self._to: list[float] = []
        self._hover = -1
        self._mix = motion.Glide(self, 1.0, motion.SLOW, step=0.06)

    def set(self, loads: list[float]):
        current = self.values()
        self._from = current if len(current) == len(loads) else [0.0] * len(loads)
        self._to = [float(v) for v in loads]
        self._mix.value = self._mix.target = 0.0
        self._mix.to(1.0)

    def values(self) -> list[float]:
        k = self._mix.value
        return [a + (b - a) * k for a, b in zip(self._from, self._to)]

    def mouseMoveEvent(self, e):
        n = len(self._to)
        self._hover = int(e.position().x() / max(1, self.width()) * n) if n else -1
        self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def paintEvent(self, _):
        p = _painter(self)
        vals = self.values()
        if not vals:
            p.setFont(theme.font(13))
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Collecting readings")
            return
        slot = self.width() / len(vals)
        bar = min(34.0, slot - 4)
        high = self.height() - 24.0
        p.setFont(theme.font(12, 500))
        for i, v in enumerate(vals):
            x = slot * i + (slot - bar) / 2
            track = QPainterPath()
            track.addRoundedRect(QRectF(x, 0, bar, high), 5, 5)
            p.fillPath(track, QColor(theme.CPU_SOFT))
            fill = QPainterPath()
            fill.addRect(QRectF(x, high - high * v / 100, bar, high * v / 100))
            p.fillPath(fill.intersected(track), QColor(theme.CPU))
            p.setPen(QColor(theme.TEXT if i == self._hover else theme.MUTED))
            label = f"{self._to[i]:.0f}%" if i == self._hover else str(i + 1)
            p.drawText(QRectF(x - 12, high + 5, bar + 24, 18), Qt.AlignCenter, label)


# --------------------------------------------------------- list of apps
class AppList(QWidget):
    """Apps using the most memory, biggest first."""

    ROW = 34

    def __init__(self, rows: int = 6, parent=None):
        super().__init__(parent)
        self.apps: list[dict] = []
        self.setFixedHeight(self.ROW * rows)

    def set(self, apps: list[dict]):
        self.apps = apps
        self.update()

    def paintEvent(self, _):
        p = _painter(self)
        if not self.apps:
            p.setFont(theme.font(13))
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Collecting readings")
            return
        w = self.width()
        name_w = min(170.0, w * 0.4)
        biggest = max(a["mem"] for a in self.apps) or 1
        for i, a in enumerate(self.apps):
            y = i * self.ROW
            p.setFont(theme.font(14, 500))
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(0, y, name_w - 12, self.ROW), Qt.AlignLeft | Qt.AlignVCenter,
                       _elide(p, a["name"], name_w - 12))
            room = w - name_w - 72
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.RAM))
            p.drawRoundedRect(QRectF(name_w, y + 12, max(4.0, room * a["mem"] / biggest), 10), 4, 4)
            p.setPen(QColor(theme.TEXT))
            p.setFont(theme.font(14))
            text = f"{a['mem']:.1f} GB" if a["mem"] >= 1 else f"{a['mem'] * 1024:.0f} MB"
            p.drawText(QRectF(w - 72, y, 72, self.ROW), Qt.AlignRight | Qt.AlignVCenter, text)


# ------------------------------------------------------- small speed trace
class SpeedTrace(QWidget):
    """Tiny tokens-per-second trace next to the status line under the composer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values: list[float] = []
        self.setFixedSize(QSize(84, 18))

    def set(self, values: list[float]):
        self.values = values[-40:]
        self.update()

    def paintEvent(self, _):
        if len(self.values) < 2:
            return
        p = _painter(self)
        top = max(self.values) * 1.35 or 1     # leave air above, so steady speed sits mid-height
        w, h = self.width() - 6, self.height() - 6
        n = len(self.values) - 1
        pts = [QPointF(3 + w * i / n, 3 + h - h * v / top) for i, v in enumerate(self.values)]
        p.setPen(QPen(QColor(theme.ACCENT), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(_smooth(pts))
