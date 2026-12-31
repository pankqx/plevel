"""Draws every picture Plevel ships from the code in plevel/mark.py and plevel/art.py:

    QT_QPA_PLATFORM=offscreen python tools/make_art.py

  assets/icons/plevel-<size>.png, assets/plevel.ico     app icons
  docs/poster.png                                       the poster
  packaging/windows/Assets/*.png                        Microsoft Store tiles
  packaging/store/*.png                                 wide pictures for the two stores

Needs numpy and Pillow (only here, never in the app).
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

from plevel import theme  # noqa: E402
from plevel.art import paint_plant  # noqa: E402
from plevel.mark import BONE, FOREST, MINT, paint_mark  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256, 512)


def rgb(c: str) -> np.ndarray:
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], float)


def clouds(w: int, h: int, seed: int) -> np.ndarray:
    """Soft uneven noise, 0 to 1: several sizes of random blobs on top of each other."""
    rnd = np.random.default_rng(seed)
    total = np.zeros((h, w))
    for cell, weight in ((420, 1.0), (190, 0.7), (80, 0.45), (30, 0.3)):
        small = rnd.random((h // cell + 3, w // cell + 3))
        layer = Image.fromarray((small * 255).astype("uint8")).resize((w + cell, h + cell), Image.BICUBIC)
        total += np.asarray(layer, float)[:h, :w] / 255 * weight
    total -= total.min()
    return total / total.max()


def paper(w: int, h: int, seed: int = 4) -> QImage:
    """The printed green ground: two inks, broken up by grain."""
    rnd = np.random.default_rng(seed + 1)
    c = clouds(w, h, seed)
    out = np.empty((h, w, 3))
    out[:] = rgb(FOREST)
    for ink, level, soft in (("#0F5A47", 0.46, 0.16), ("#2E8A70", 0.66, 0.13), (MINT, 0.84, 0.12)):
        coarse = np.kron(rnd.random((h // 2 + 1, w // 2 + 1)), np.ones((2, 2)))[:h, :w]
        out[c + (coarse - 0.5) * 2 * soft > level] = rgb(ink)
    data = np.dstack([out.astype("uint8"), np.full((h, w), 255, "uint8")]).copy()
    return QImage(data.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()


def blank(w: int, h: int, colour: str | None = None) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(colour) if colour else Qt.transparent)
    return img


def icon(size: int, tile: bool = True) -> QImage:
    img = blank(size, size)
    p = QPainter(img)
    paint_mark(p, QRectF(0, 0, size, size), tile=tile, small=size < 40)
    p.end()
    return img


def words(p: QPainter, x: float, y: float, text: str, px: int, colour: str, display=True, weight=700):
    p.setFont(theme.font(px, weight, display))
    p.setPen(QColor(colour))
    p.drawText(round(x), round(y), text)


def poster() -> QImage:
    img = paper(1200, 1800)
    p = QPainter(img)
    paint_plant(p, QRectF(60, 210, 1080, 1368), line=BONE)
    words(p, 78, 1716, "plevel", 150, BONE)
    p.setRenderHint(QPainter.Antialiasing)
    p.end()
    return img


def wide(w: int, h: int, line: str) -> QImage:
    img = paper(w, h, 9)
    p = QPainter(img)
    paint_plant(p, QRectF(w * 0.58, h * 0.05, w * 0.40, h * 0.93), line=BONE)
    words(p, w * 0.065, h * 0.50, "plevel", round(h * 0.23), BONE)
    words(p, w * 0.07, h * 0.62, line, round(h * 0.044), BONE, display=False, weight=500)
    p.end()
    return img


def store_tile(w: int, h: int, plate: bool = True) -> QImage:
    img = blank(w, h, FOREST if plate else None)
    p = QPainter(img)
    side = min(w, h) * (0.72 if plate else 1.0)
    paint_mark(p, QRectF((w - side) / 2, (h - side) / 2, side, side), small=side < 34)
    p.end()
    return img


def main():
    app = QGuiApplication([])
    theme.load_fonts()
    icons, store, windows = ROOT / "assets/icons", ROOT / "packaging/store", ROOT / "packaging/windows/Assets"
    for d in (icons, store, windows):
        d.mkdir(parents=True, exist_ok=True)
    for s in SIZES:
        icon(s).save(str(icons / f"plevel-{s}.png"))
    frames = [Image.open(icons / f"plevel-{s}.png") for s in (256, 128, 64, 48, 32, 24, 16)]
    frames[0].save(ROOT / "assets/plevel.ico", sizes=[f.size for f in frames], append_images=frames[1:])
    poster().save(str(ROOT / "docs/poster.png"))
    wide(1920, 1080, "Your own AI models, on your own machine").save(str(store / "hero-1920x1080.png"))
    wide(1920, 640, "Your own AI models, on your own machine").save(str(store / "snap-banner-1920x640.png"))
    # names and sizes the Windows package needs
    for name, w, h in (("StoreLogo", 50, 50), ("Square44x44Logo", 44, 44), ("Square71x71Logo", 71, 71),
                       ("Square150x150Logo", 150, 150), ("Square310x310Logo", 310, 310), ("Wide310x150Logo", 310, 150),
                       ("SplashScreen", 620, 300)):
        for scale in (100, 200):
            store_tile(w * scale // 100, h * scale // 100).save(str(windows / f"{name}.scale-{scale}.png"))
    for s in (16, 24, 32, 48, 256):             # the taskbar uses these, without a plate behind them
        icon(s).save(str(windows / f"Square44x44Logo.targetsize-{s}_altform-unplated.png"))
    print("done")
    del app


if __name__ == "__main__":
    main()
