"""The list of chats in the sidebar. Each row carries its own "more" button."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QMenu, QStyle, QStyledItemDelegate

from . import icons, theme

ROW, HEADER = 37, 34
MORE = 30           # width of the "more" button at the end of a row


class _ChatRow(QStyledItemDelegate):
    """Paints the title, and three dots on the row you point at or have open."""

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(ROW if index.data(Qt.UserRole) is not None else HEADER)
        return size

    def paint(self, p: QPainter, option, index):
        r = QRectF(option.rect).adjusted(0, 1, 0, -1)
        title = index.data(Qt.DisplayRole) or ""
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if index.data(Qt.UserRole) is None:                 # "Today", "Yesterday"
            p.setFont(theme.font(13, 500))
            p.setPen(QColor(theme.MUTED))
            p.drawText(r.adjusted(11, 0, 0, -4), Qt.AlignLeft | Qt.AlignBottom, title)
            p.restore()
            return
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        if selected or hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.SURFACE3 if selected else theme.BG))
            p.drawRoundedRect(r, theme.R_MD, theme.R_MD)
        room = r.width() - 22
        if selected or hover:
            room -= MORE - 8
            view = self.parent()
            on_dots = view.dots_row == index.row()
            icons.paint(p, "ellipsis", r.right() - MORE + 6, r.center().y() - 8, 16,
                        theme.TEXT if on_dots else theme.MUTED)
        p.setFont(theme.font(14))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(r.x() + 11, r.y(), room, r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(title, Qt.ElideRight, int(room)))
        p.restore()


class ChatList(QListWidget):
    open_requested = Signal(int)
    rename_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dots_row = -1                      # the row whose three dots the mouse is on
        self.setItemDelegate(_ChatRow(self))
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._right_click)

    # ---- helpers ------------------------------------------------------
    def chat_at(self, pos: QPoint) -> tuple[QListWidgetItem | None, int | None]:
        item = self.itemAt(pos)
        return item, item.data(Qt.UserRole) if item else None

    def dots_rect(self, item: QListWidgetItem) -> QRect:
        r = self.visualItemRect(item)
        return QRect(r.right() - MORE, r.y(), MORE + 1, r.height())

    def _on_dots(self, pos: QPoint) -> bool:
        item, cid = self.chat_at(pos)
        return cid is not None and self.dots_rect(item).contains(pos)

    def show_menu(self, chat_id: int, at: QPoint) -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        rename = menu.addAction("Rename\tF2")
        delete = menu.addAction("Delete\tDel")
        rename.triggered.connect(lambda: self.rename_requested.emit(chat_id))
        delete.triggered.connect(lambda: self.delete_requested.emit(chat_id))
        menu.popup(at)
        return menu

    # ---- events -------------------------------------------------------
    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if e.button() == Qt.LeftButton and self._on_dots(pos):
            item, cid = self.chat_at(pos)
            self.show_menu(cid, self.viewport().mapToGlobal(self.dots_rect(item).bottomLeft()))
            return                              # the dots open a menu, not the chat
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        pos = e.position().toPoint()
        _, cid = self.chat_at(pos)
        super().mouseReleaseEvent(e)
        if e.button() == Qt.LeftButton and cid is not None and not self._on_dots(pos):
            self.open_requested.emit(cid)

    def mouseDoubleClickEvent(self, e):
        _, cid = self.chat_at(e.position().toPoint())
        if cid is not None and not self._on_dots(e.position().toPoint()):
            self.rename_requested.emit(cid)

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        row = self.row(self.itemAt(pos)) if self._on_dots(pos) else -1
        if row != self.dots_row:
            self.dots_row = row
            self.viewport().setCursor(Qt.PointingHandCursor if row >= 0 else Qt.ArrowCursor)
            self.viewport().update()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        self.dots_row = -1
        super().leaveEvent(e)

    def keyPressEvent(self, e):
        item = self.currentItem()
        cid = item.data(Qt.UserRole) if item else None
        if cid is not None and e.key() == Qt.Key_F2:
            self.rename_requested.emit(cid)
        elif cid is not None and e.key() == Qt.Key_Delete:
            self.delete_requested.emit(cid)
        elif cid is not None and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.open_requested.emit(cid)
        else:
            super().keyPressEvent(e)

    def _right_click(self, pos: QPoint):
        _, cid = self.chat_at(pos)
        if cid is not None:
            self.show_menu(cid, self.viewport().mapToGlobal(pos))
