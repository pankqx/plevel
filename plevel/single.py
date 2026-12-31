"""One Plevel per user. Starting it again brings the open window to the front instead of
opening a second one on the same chats."""

from __future__ import annotations

import getpass
import hashlib

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def _name() -> str:
    # a hash, because user names may hold characters a socket name can't
    return "plevel-" + hashlib.sha1(getpass.getuser().encode()).hexdigest()[:12]


class SingleInstance(QObject):
    """`claim()` returns False when another Plevel is running; that one has then been told to show itself."""

    show_requested = Signal()

    def __init__(self, name: str = "", parent=None):
        super().__init__(parent)
        self.name = name or _name()
        self.server: QLocalServer | None = None

    def claim(self) -> bool:
        s = QLocalSocket()
        s.connectToServer(self.name)
        if s.waitForConnected(400):
            s.write(b"show")
            s.waitForBytesWritten(400)
            s.disconnectFromServer()
            return False
        QLocalServer.removeServer(self.name)        # left behind by a crash
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._called)
        self.server.listen(self.name)
        return True

    def _called(self):
        while self.server.hasPendingConnections():
            self.server.nextPendingConnection().close()
        self.show_requested.emit()

    def release(self):
        if self.server:
            self.server.close()
