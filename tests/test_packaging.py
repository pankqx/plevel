"""The packages for Windows and Ubuntu: names, versions and files fit together.

    python tests/test_packaging.py
"""

import json
import re
import sys
import tempfile
from pathlib import Path
from xml.dom import minidom

import sandbox  # noqa: E402,F401  (first: it points everything at throwaway folders)

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from plevel import __version__, selftest, system, theme  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging" / "windows"))
import build as windows  # noqa: E402

TMP = Path(tempfile.mkdtemp())


def test_versions():
    parts = __version__.split(".")
    assert len(parts) == 3 and all(p.isdigit() for p in parts) and parts[0] != "0", "the Microsoft Store refuses 0.x"
    snap = (ROOT / "snap" / "snapcraft.yaml").read_text(encoding="utf-8")
    assert re.search(r'^version: "([\d.]+)"', snap, re.M).group(1) == __version__
    assert "https://ollama.com" in snap.split("description: |")[1][:300], "both stores want this said first"


def test_windows_manifest():
    identity = json.loads((ROOT / "packaging/windows/identity.json").read_text(encoding="utf-8"))
    doc = minidom.parseString(windows.manifest(identity))
    me = doc.getElementsByTagName("Identity")[0]
    assert me.getAttribute("Version") == __version__ + ".0" and me.getAttribute("Name") == identity["name"]
    assert "{" not in windows.manifest({**identity, "displayName": "A & B"}).split("?>", 1)[1].split("-->", 1)[1]
    text = windows.manifest(identity)
    for name in set(re.findall(r"Assets\\(\w+)\.png", text)):
        for scale, factor in ((100, 1), (200, 2)):
            f = ROOT / "packaging/windows/Assets" / f"{name}.scale-{scale}.png"
            img = QImage(str(f))
            assert not img.isNull(), f
            size = {"StoreLogo": (50, 50), "SplashScreen": (620, 300)}.get(name) or tuple(int(n) for n in re.findall(r"\d+", name))
            assert (img.width(), img.height()) == (size[0] * factor, size[1] * factor), (f, img.size())


def test_icons():
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        assert QImage(str(ROOT / f"assets/icons/plevel-{size}.png")).width() == size
        assert f" {size} " in (ROOT / "launcher.sh").read_text() or f" {size};" in (ROOT / "launcher.sh").read_text()
    assert (ROOT / "assets/plevel.ico").stat().st_size > 2000 and QImage(str(ROOT / "snap/gui/plevel.png")).width() == 256


def test_scripts_run_in_their_own_process():
    f = TMP / "a.py"
    f.write_text("raise SystemExit(0)\n")
    assert system.run_python(f, 20)[0] is False, "leaving early is not the same as being right"
    f.write_text("while True: pass\n")
    assert system.run_python(f, 1) == (False, "it ran too long")


def test_everything_is_inside():
    report = TMP / "report.txt"
    code = selftest.run_all(str(report))
    assert code == 0 and "ALL OK" in report.read_text(encoding="utf-8"), report.read_text(encoding="utf-8")


if __name__ == "__main__":
    app = QApplication([])
    theme.load_fonts()
    theme.install(app, "light")
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL OK")
