"""Small tools that float over the map: the colour picker, the panel for the look of the whole map,
and the box in which a name or a note is written right where it stands."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget

from . import motion, theme
from .arrangement import INKS, Arrangement
from .controls import IconButton, Segmented

INK_NAMES = {"plain": "Plain", "leaf": "Leaf", "honey": "Honey", "sky": "Sky", "clay": "Clay", "plum": "Plum", "slate": "Slate"}


class Swatches(QWidget):
    """A row of colours. The current one wears a ring."""

    chosen = Signal(str)

    def __init__(self, current: str = "plain", parent=None):
        super().__init__(parent)
        self.names = ["plain", *INKS]
        self.current = current if current in self.names else "plain"
        self.over = -1
        self.setFixedSize(len(self.names) * 34 + 16, 46)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Colour")

    def _at(self, x: float) -> int:
        i = int((x - 8) // 34)
        return i if 0 <= i < len(self.names) else -1

    def mouseMoveEvent(self, e):
        self.over = self._at(e.position().x())
        self.setToolTip(INK_NAMES[self.names[self.over]] if self.over >= 0 else "")
        self.update()

    def leaveEvent(self, _):
        self.over = -1
        self.update()

    def mouseReleaseEvent(self, e):
        i = self._at(e.position().x())
        if i >= 0:
            self._choose(i)

    def keyPressEvent(self, e):
        i = self.names.index(self.current)
        if e.key() in (Qt.Key_Left, Qt.Key_Right):
            self.current = self.names[(i + (1 if e.key() == Qt.Key_Right else -1)) % len(self.names)]
            self.update()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self._choose(i)
        else:
            super().keyPressEvent(e)

    def _choose(self, i: int):
        self.current = self.names[i]
        self.update()
        self.chosen.emit(self.current)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, name in enumerate(self.names):
            fill, line = theme.ink(name)
            mid = QPointF(8 + 34 * i + 17, 23)
            grow = 1.5 if i == self.over else 0
            p.setPen(QPen(QColor(line), 1.8))
            p.setBrush(QColor(fill))
            p.drawEllipse(mid, 10 + grow, 10 + grow)
            if name == self.current:
                p.setPen(QPen(QColor(theme.TEXT), 1.6))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(mid, 14.5, 14.5)


class LookPanel(QWidget):
    """How the whole map looks. Every choice shows at once and can be taken back."""

    changed = Signal(str, str)          # "shape" / "paint" / "ground", the choice
    asked = Signal(str)                 # "undo", "redo", "tidy"

    ROWS = (("shape", "Shape", [("columns", "Columns", "columns-2"), ("tree", "Tree", "network"), ("sides", "Both sides", "waypoints")]),
            ("paint", "Colours", [("one", "As I choose", ""), ("branch", "One per branch", "")]),
            ("ground", "Ground", [("grain", "Grain", ""), ("dots", "Dots", ""), ("plain", "Plain", "")]))

    def __init__(self, state: Arrangement, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 8)
        lay.setSpacing(5)
        self.rows: dict[str, Segmented] = {}
        for key, name, options in self.ROWS:
            title = QLabel(name)
            title.setObjectName("section")
            lay.addWidget(title)
            row = Segmented(options)
            row.setFixedWidth(330)
            row.set_value(getattr(state, key))
            row.pos_.jump(row.index)
            row.chosen.connect(lambda v, k=key: self.changed.emit(k, v))
            lay.addWidget(row)
            lay.addSpacing(6)
            self.rows[key] = row
        foot = QHBoxLayout()
        foot.setSpacing(2)
        for key, icon, text, tip in (("undo", "undo-2", "Undo", "Take back the last change to the map (Ctrl+Z)"),
                                     ("tidy", "scan", "Tidy up", "Put every dragged card back in its place")):
            b = IconButton(icon, tip, text, size=30)
            b.clicked.connect(lambda _=False, k=key: self.asked.emit(k))
            foot.addWidget(b)
        foot.addStretch(1)
        lay.addLayout(foot)


class Editor(QPlainTextEdit):
    """Writing on the map itself. Enter ends a name; a note keeps its line breaks and ends with Esc,
    Ctrl+Enter or a click somewhere else. `written` comes once, with None when nothing should change."""

    written = Signal(object)

    def __init__(self, parent: QWidget, text: str, box: QRectF, px: float, weight: int, lines: bool, fill: str, hint: str = ""):
        super().__init__(parent)
        self.setObjectName("mapedit")
        self.lines, self._over = lines, False
        family = theme.UI_CSS if lines else theme.DISPLAY_CSS
        self.setStyleSheet(f"QPlainTextEdit#mapedit {{ background-color: {fill}; color: {theme.TEXT}; border: 2px solid {theme.LINK};"
                           f" border-radius: {theme.R_MD}px; padding: {4 if lines else 0}px 6px; font-family: {family}; font-size: {round(px)}px; font-weight: {weight}; }}")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setPlaceholderText(hint)
        self.setPlainText(text)
        self._least = box.height()
        self.setGeometry(box.toRect())
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        self.show()
        self._fit()
        if lines:
            self.moveCursor(QTextCursor.End)
        else:
            self.selectAll()
        self.setFocus(Qt.OtherFocusReason)
        motion.fade_in(self, motion.FAST)

    def _fit(self, *_):
        need = self.document().size().height() * self.fontMetrics().lineSpacing() + (24 if self.lines else 12)
        self.setFixedHeight(int(max(self._least, min(need, self.parentWidget().height() - self.y() - 8))))

    def finish(self, keep: bool = True):
        if self._over:
            return
        self._over = True
        text = self.toPlainText().strip()
        self.hide()
        self.deleteLater()
        self.written.emit((text if self.lines else " ".join(text.split())) if keep else None)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.finish(keep=self.lines)            # a note is kept; a name goes back to what it was
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and (not self.lines or e.modifiers() & Qt.ControlModifier):
            self.finish()
        else:
            super().keyPressEvent(e)

    def event(self, e):
        # Esc and Ctrl+Z belong to the text while somebody writes, not to the window's shortcuts
        if e.type() == e.Type.ShortcutOverride:
            e.accept()
            return True
        return super().event(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.finish()
