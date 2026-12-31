# Builds dist/Plevel (a folder with everything inside, no Python needed):
#
#     pip install pyinstaller
#     pyinstaller --noconfirm packaging/plevel.spec
#
# The Windows package, the Store package and the snap are all made from that folder.
import sys
from pathlib import Path

import docx
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
WINDOWS = sys.platform == "win32"

a = Analysis(
    [str(ROOT / "packaging" / "start.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "plevel" / "assets"), "plevel/assets"),
           *collect_data_files("docx"), *collect_data_files("pptx"),          # the empty Word and PowerPoint files they start from
           # python-docx opens "parts/../templates": on Linux that only works when the folder "parts" is really there
           (str(Path(docx.__file__).parent / "parts" / "__init__.py"), "docx/parts"),
           *collect_data_files("ddgs")],
    # loaded by name while running, so PyInstaller can't see them
    hiddenimports=[*collect_submodules("ddgs"), *collect_submodules("plevel"),
                   "markdown.extensions.fenced_code", "markdown.extensions.tables", "markdown.extensions.sane_lists", "markdown.extensions.nl2br",
                   *collect_submodules("pygments.lexers"), *collect_submodules("pygments.styles")],
    excludes=["tkinter", "setuptools", "pkg_resources", "numpy", "PIL.ImageTk", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml",
              "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization"],
    noarchive=False,
)

# Qt parts that come along without being used: they would double the size
UNUSED = ("Qt6Qml", "Qt6Quick", "Qt6VirtualKeyboard", "Qt6WebEngine", "opengl32sw", "Qt6Multimedia", "Qt6ShaderTools", "/qml/", "/translations/")
a.binaries = [b for b in a.binaries if not any(u in b[0].replace("\\", "/").replace("libQt6", "Qt6") for u in UNUSED)]
# "default-docx-template" is an unpacked copy nobody reads, and a Store package may not hold a file called [Content_Types].xml
a.datas = [d for d in a.datas if not any(u in d[0].replace("\\", "/") for u in (
    "PySide6/translations/", "PySide6/Qt/translations/", "/qml/", "default-docx-template"))]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Plevel" if WINDOWS else "plevel",
    icon=str(ROOT / "assets" / "plevel.ico"),
    console=False,
    version=str(ROOT / "build" / "version.txt") if WINDOWS and (ROOT / "build" / "version.txt").exists() else None,
    upx=False,
)
COLLECT(exe, a.binaries, a.datas, name="Plevel", upx=False)
