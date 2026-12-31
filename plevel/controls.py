"""Small hand-painted controls: icon buttons and the segmented switch."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QLabel, QSizePolicy, QWidget

from . import icons, motion, theme


def mix(a: str, b: str, k: float) -> QColor:
    """Blend two colours: k=0 gives a, k=1 gives b."""
    x, y = QColor(a), QColor(b)
    return QColor.fromRgbF(*(p + (q - p) * k for p, q in zip(x.getRgbF()[:3], y.getRgbF()[:3])))


class ElidedLabel(QLabel):
    """One line of text that ends in "…" when there is no room, instead of pushing things away."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)

    def minimumSizeHint(self) -> QSize:
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, _):
        p = QPainter(self)
        r = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, r.width())
        p.setPen(self.palette().windowText().color())
        p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, text)


class IconButton(QAbstractButton):
    """An icon, optionally with text, whose background eases in on hover.

    kind: "quiet" (blends in), "solid" (the send button). `flush` drops the background and
    the padding, so the icon lines up exactly with the text above it."""

    def __init__(self, icon: str, tip: str = "", text: str = "", kind: str = "quiet",
                 size: int = 36, on: str = "BG",
                 flush: bool = False, parent=None):
        super().__init__(parent)
        self.icon_name, self.kind, self.box, self.on = icon, kind, size, on
        self.flush = flush
        self.menu_mark = False              # a small chevron after the text
        self.lit = False                    # drawn like a checked button: this choice is in effect
        self.setText(text)
        self.setToolTip(tip)
        self.setAccessibleName(text or tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)    # keyboard focus ring only, never after a click
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.hover = motion.Glide(self, 0.0, motion.FAST)
        self.toggled.connect(lambda *_: self.update())

    def set_icon(self, name: str, tip: str = ""):
        self.icon_name = name
        if tip:
            self.setToolTip(tip)
            self.setAccessibleName(tip)
        self.update()

    def setText(self, text: str):
        super().setText(text)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        w = self.box
        if self.text() and self.flush:
            w = 24 + self._metrics().horizontalAdvance(self.text()) + 2
        elif self.text():
            w = 34 + self._metrics().horizontalAdvance(self.text()) + 12 + (16 if self.menu_mark else 0)
        return QSize(int(w), self.box)

    minimumSizeHint = sizeHint

    def _metrics(self):
        return QFontMetricsF(theme.font(13, 500))

    def enterEvent(self, e):
        self.hover.to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.hover.to(0.0)
        super().leaveEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        if self.isDown():
            r.adjust(1, 1, -1, -1)          # a small press, felt more than seen
        k = self.hover.value if self.isEnabled() else 0.0
        if self.kind == "solid":
            fill = mix(theme.ACCENT, theme.ACCENT_HOVER, k) if self.isEnabled() else QColor(theme.SURFACE3)
            ink = theme.ON_ACCENT if self.isEnabled() else theme.SUBTLE
        elif self.isChecked() or self.lit:
            fill, ink = QColor(theme.ACCENT_SOFT), theme.LINK
        else:
            base = getattr(theme, self.on)
            over = theme.SURFACE if self.on == "BG" else theme.SURFACE3
            fill = mix(base, over, k)
            ink = theme.SUBTLE if not self.isEnabled() else theme.TEXT if k > 0.5 else theme.MUTED
        p.setPen(QPen(QColor(theme.TEXT if self.kind == "solid" else theme.ACCENT), 1.5)
                 if self.hasFocus() else Qt.NoPen)
        p.setBrush(Qt.NoBrush if self.flush else fill)
        radius = r.height() / 2 if self.kind == "solid" else theme.R_MD
        p.drawRoundedRect(r.adjusted(0.75, 0.75, -0.75, -0.75), radius, radius)
        size = 18 if not self.text() else 16
        x = (self.width() - size) / 2 if not self.text() else 1 if self.flush else 10
        icons.paint(p, self.icon_name, x, (self.height() - size) / 2, size, ink)
        if self.text():
            p.setFont(theme.font(13, 500))
            p.setPen(QColor(ink))
            left = 24 if self.flush else 32
            p.drawText(QRectF(left, 0, self.width() - left, self.height()), Qt.AlignLeft | Qt.AlignVCenter, self.text())
            if self.menu_mark:
                icons.paint(p, "chevron-down", self.width() - 24, (self.height() - 14) / 2, 14, ink)


class Segmented(QWidget):
    """A row of choices with a highlight that slides to the chosen one."""

    chosen = Signal(str)

    def __init__(self, options: list[tuple[str, str, str]], parent=None):
        """options: (value, label, icon)"""
        super().__init__(parent)
        self.options = options
        self.index = 0
        self.compact = False                # icons without their words
        self.setFixedHeight(38)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.pos_ = motion.Glide(self, 0.0, motion.NORMAL)

    def value(self) -> str:
        return self.options[self.index][0]

    def set_value(self, value: str):
        self.index = next((i for i, o in enumerate(self.options) if o[0] == value), 0)
        self.setAccessibleName(self.options[self.index][1])
        self.pos_.to(self.index)

    def _pick(self, i: int):
        i = max(0, min(len(self.options) - 1, i))
        if i != self.index:
            self.set_value(self.options[i][0])
            self.chosen.emit(self.options[i][0])

    def mousePressEvent(self, e):
        self._pick(int(e.position().x() / self.width() * len(self.options)))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Left, Qt.Key_Right):
            self._pick(self.index + (1 if e.key() == Qt.Key_Right else -1))
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 1.5) if self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(theme.SURFACE))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), theme.R_MD, theme.R_MD)
        w = self.width() / len(self.options)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.SURFACE3 if theme.NAME == "dark" else theme.BG))
        p.drawRoundedRect(QRectF(self.pos_.value * w + 3.5, 3.5, w - 7, self.height() - 7), theme.R_SM, theme.R_SM)
        f = theme.font(13, 500)
        p.setFont(f)
        for i, (_, label, icon) in enumerate(self.options):
            label = "" if self.compact else label
            ink = theme.TEXT if i == self.index else theme.MUTED
            tw = p.fontMetrics().horizontalAdvance(label)
            pad = 0 if not icon else 21 if label else 16
            x = i * w + (w - tw - pad) / 2
            if icon:
                icons.paint(p, icon, x, 11, 16, ink)
            p.setPen(QColor(ink))
            p.drawText(QRectF(x + pad, 0, w, self.height()), Qt.AlignLeft | Qt.AlignVCenter, label)
