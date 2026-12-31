"""Line icons (Lucide, ISC licence) tinted to any colour and cached as sharp pixmaps."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import theme


@lru_cache(maxsize=256)
def pixmap(name: str, colour: str, size: int = 18, dpr: float = 1.0) -> QPixmap:
    svg = (theme.ASSETS / "icons" / f"{name}.svg").read_text(encoding="utf-8").replace("currentColor", colour)
    px = QPixmap(round(size * dpr), round(size * dpr))
    px.fill(Qt.transparent)
    p = QPainter(px)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px.width(), px.height()))
    p.end()
    px.setDevicePixelRatio(dpr)
    return px


def icon(name: str, colour: str, size: int = 18) -> QIcon:
    return QIcon(pixmap(name, colour, size, 2.0))


def paint(p: QPainter, name: str, x: float, y: float, size: int, colour: str) -> None:
    """Draw an icon with its top-left corner at (x, y)."""
    dpr = p.device().devicePixelRatioF()
    p.drawPixmap(QRectF(x, y, size, size), pixmap(name, colour, size, dpr),
                 QRectF(0, 0, round(size * dpr), round(size * dpr)))
