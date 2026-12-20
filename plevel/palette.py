"""Ctrl+K: type a few letters, jump to any action, model or chat."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate,
    QVBoxLayout, QWidget,
)

from . import icons, motion, theme


@dataclass
class Command:
    title: str
    run: Callable[[], None]
    icon: str = "chevron-right"
    hint: str = ""           # a shortcut, or what kind of thing this is
    words: str = ""          # extra words that should also find it


def score(query: str, text: str) -> int | None:
    """How well `query` matches: its letters must appear in order. Higher is better."""
    q, t = query.lower().replace(" ", ""), text.lower()
    if not q:
        return 0
    if query.lower() in t:
        at = t.index(query.lower())
        return 1000 - at + (200 if at == 0 or t[at - 1] in " -_:./" else 0)
    total, last = 0, -1
    for ch in q:
        at = t.find(ch, last + 1)
        if at < 0:
            return None
        total += 12 if at == last + 1 else 8 if at == 0 or t[at - 1] in " -_:./" else 1
        last = at
    return total


def search(query: str, commands: list[Command], limit: int = 40) -> list[Command]:
    query = query.strip()
    found = []
    for i, c in enumerate(commands):
        s = score(query, c.title)
        if s is None and c.words and query.lower() in c.words.lower():
            s = 50
        if s is not None:
            found.append((-s, i, c))
    found.sort(key=lambda f: f[:2])
    return [c for *_, c in found[:limit]]


class _Row(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(100, 42)

    def paint(self, p: QPainter, option, index):
        c: Command = index.data(Qt.UserRole)
        r = QRectF(option.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        chosen = bool(option.state & QStyle.State_Selected)
        if chosen:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT_SOFT))
            p.drawRoundedRect(r.adjusted(0, 1, 0, -1), theme.R_MD, theme.R_MD)
        icons.paint(p, c.icon, r.x() + 14, r.y() + 12, 18, theme.LINK if chosen else theme.MUTED)
        p.setFont(theme.font(13))
        hint_w = p.fontMetrics().horizontalAdvance(c.hint) + 14
        p.setPen(QColor(theme.MUTED))
        p.drawText(r.adjusted(0, 0, -14, 0), Qt.AlignRight | Qt.AlignVCenter, c.hint)
        p.setFont(theme.font(14, 500))
        p.setPen(QColor(theme.TEXT))
        room = r.width() - 46 - hint_w - 14
        p.drawText(QRectF(r.x() + 46, r.y(), room, r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(c.title, Qt.ElideRight, int(room)))
        p.restore()


class CommandPalette(QWidget):
    """Covers the window with a plain dim layer and shows the search panel on top."""

    WIDTH, MAX_ROWS = 600, 9

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.commands: list[Command] = []
        self.panel = QFrame(self)
        self.panel.setObjectName("palettePanel")
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Find a chat, model or action")
        self.edit.textChanged.connect(self._filter)
        self.edit.installEventFilter(self)
        lay.addWidget(self.edit)
        self.list = QListWidget()
        self.list.setItemDelegate(_Row(self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setMouseTracking(True)
        self.list.itemEntered.connect(self.list.setCurrentItem)
        self.list.itemClicked.connect(lambda *_: self._run())
        lay.addWidget(self.list)
        self.none = QLabel("Nothing matches. Try fewer letters.")
        self.none.setObjectName("muted")
        self.none.setContentsMargins(14, 6, 0, 10)
        lay.addWidget(self.none)
        self.shown = motion.Glide(self, 0.0, 150, changed=self._place)
        parent.installEventFilter(self)
        self.hide()

    def open(self, commands: list[Command]):
        self.commands = commands
        self.setGeometry(self.parentWidget().rect())
        self.panel.setStyleSheet(
            f"QFrame#palettePanel {{ background-color: {theme.BG}; border: 1px solid {theme.BORDER};"
            f" border-radius: {theme.R_LG}px; }}"
            f" QLineEdit {{ border: none; background: transparent; font-size: 17px; padding: 8px 12px; }}")
        self.edit.clear()
        self._filter("")
        self.show()
        self.raise_()
        self.edit.setFocus()
        self.shown.value = self.shown.target = 0.0
        self.shown.to(1.0)

    def dismiss(self):
        self.hide()
        self.parentWidget().setFocus()

    def _filter(self, text: str):
        self.list.clear()
        for c in search(text, self.commands):
            it = QListWidgetItem()
            it.setData(Qt.UserRole, c)
            self.list.addItem(it)
        n = self.list.count()
        self.list.setCurrentRow(0)
        self.list.setVisible(n > 0)
        self.none.setVisible(n == 0)
        self.list.setFixedHeight(42 * min(n, self.MAX_ROWS) + 4)
        self._place()

    def _place(self):
        w = min(self.WIDTH, self.width() - 60)
        self.panel.setFixedWidth(w)
        self.panel.adjustSize()
        drop = round(12 * (1 - self.shown.value))
        self.panel.move(QPoint((self.width() - w) // 2, max(30, self.height() // 7) - drop))
        self.update()

    def _run(self):
        item = self.list.currentItem()
        if item:
            c = item.data(Qt.UserRole)
            self.dismiss()
            c.run()

    def paintEvent(self, _):
        dim = QColor(theme.INK)
        dim.setAlphaF(0.45 * self.shown.value)
        QPainter(self).fillRect(self.rect(), dim)

    def mousePressEvent(self, e):
        if not self.panel.geometry().contains(e.position().toPoint()):
            self.dismiss()

    def eventFilter(self, obj, e):
        if obj is self.parentWidget():
            if e.type() == QEvent.Resize and self.isVisible():
                self.setGeometry(obj.rect())
                self._place()
            return False
        if e.type() == QEvent.ShortcutOverride and e.key() == Qt.Key_Escape:
            e.accept()               # Esc closes the palette instead of stopping the reply
            return True
        if e.type() == QEvent.KeyPress:
            if e.key() == Qt.Key_Escape:
                self.dismiss()
                return True
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self._run()
                return True
            if e.key() in (Qt.Key_Down, Qt.Key_Up) and self.list.count():
                step = 1 if e.key() == Qt.Key_Down else -1
                self.list.setCurrentRow((self.list.currentRow() + step) % self.list.count())
                return True
        return False
