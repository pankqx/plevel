"""Every animation in Plevel goes through here.

The rule: motion answers something (a click, a new reading, a new message), then stops.
Nothing loops while the app is idle, so the graphics cost nothing while the model works.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve, QObject, QPropertyAnimation, Qt, QVariantAnimation,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QScrollArea, QWidget

FAST, NORMAL, SLOW = 130, 220, 650      # ms: hover, panels, readings
_reduced = False


def set_reduced(on: bool) -> None:
    global _reduced
    _reduced = bool(on)


def reduced() -> bool:
    return _reduced


def on_screen(w: QWidget) -> bool:
    return w.isVisible() and not w.window().isMinimized()


class Glide(QObject):
    """A number that eases to its target and repaints its widget on the way.

    Retargeting mid-flight starts from the current value, so it never jumps. If the widget
    is hidden, or the user asked for less motion, the value is set with no animation."""

    def __init__(self, widget: QWidget, value: float = 0.0, ms: int = NORMAL,
                 curve=QEasingCurve.OutCubic, changed=None, step: float = 0.0):
        """`step` is the smallest change worth a repaint. Set it to about half a pixel and
        slow movements stop painting frames nobody could tell apart."""
        super().__init__(widget)
        self.step = step
        self._painted = float(value)
        self.widget = widget
        self.value = float(value)
        self.target = float(value)
        self._changed = changed or widget.update
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(ms)
        self._anim.setEasingCurve(curve)
        self._anim.valueChanged.connect(self._tick)

    def _tick(self, v):
        self.value = float(v)
        if self.value == self.target or abs(self.value - self._painted) >= self.step:
            self._painted = self.value
            self._changed()

    def to(self, target: float) -> None:
        target = float(target)
        if target == self.target:
            return
        self.target = target
        self._anim.stop()
        if _reduced or not on_screen(self.widget):
            self._tick(target)
            return
        self._anim.setStartValue(self.value)
        self._anim.setEndValue(target)
        self._anim.start()

    def jump(self, value: float) -> None:
        self._anim.stop()
        self.target = float(value)
        self._tick(value)

    def running(self) -> bool:
        return self._anim.state() == QVariantAnimation.Running


def fade_in(widget: QWidget, ms: int = NORMAL) -> None:
    if _reduced:
        return
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.OutCubic)
    # An effect makes Qt paint the widget twice, so drop it as soon as it is done.
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))
    widget._fade = anim
    anim.start()


def crossfade(widget: QWidget, change, ms: int = NORMAL) -> None:
    """Run `change()` and dissolve from the old look to the new one.

    The trick: photograph the widget, lay the photo on top, change everything underneath at
    once, then fade the photo. However big the change is, only one picture is animated."""
    old = getattr(widget, "_curtain", None)
    if old is not None:
        old.hide()
    if _reduced or not on_screen(widget):
        change()
        return
    curtain = QLabel(widget)
    curtain.setAttribute(Qt.WA_TransparentForMouseEvents)
    curtain.setPixmap(widget.grab())
    curtain.setGeometry(widget.rect())
    effect = QGraphicsOpacityEffect(curtain)
    curtain.setGraphicsEffect(effect)
    curtain.show()
    curtain.raise_()
    widget._curtain = curtain
    try:
        change()
    finally:
        curtain.raise_()
        anim = QPropertyAnimation(effect, b"opacity", curtain)
        anim.setDuration(ms)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.InOutQuad)

        def done():
            if getattr(widget, "_curtain", None) is curtain:
                widget._curtain = None
            curtain.deleteLater()

        anim.finished.connect(done)
        anim.start()


class SmoothScrollArea(QScrollArea):
    """Mouse-wheel steps glide. Touchpads already send smooth pixels, so they pass through."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._goal = 0
        self._anim = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def wheelEvent(self, e):
        step = e.angleDelta().y()
        if _reduced or not step or not e.pixelDelta().isNull() or e.modifiers():
            self._anim.stop()
            super().wheelEvent(e)
            return
        bar = self.verticalScrollBar()
        start = self._goal if self._anim.state() == QPropertyAnimation.Running else bar.value()
        self._goal = max(bar.minimum(), min(bar.maximum(), start - round(step * 0.9)))
        self._anim.stop()
        self._anim.setStartValue(bar.value())
        self._anim.setEndValue(self._goal)
        self._anim.start()
        e.accept()
