import os
import signal
import sys

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import APP_NAME, theme
from .main_window import MainWindow
from .mark import tile_pixmap
from .single import SingleInstance
from .system import check_file


def main() -> int:
    if sys.argv[1:2] == ["--check"]:    # Test Drive in a packaged Plevel: run one small file, nothing else
        check_file(*sys.argv[2:4])
        return 0
    if hasattr(signal, "SIGHUP"):       # closing the terminal must not close the app
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    if sys.platform == "win32":         # its own button in the taskbar, not one shared with Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("pankqx.plevel")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("plevel")
    one = SingleInstance()
    if not one.claim():
        return 0
    theme.load_fonts()
    app.setStyle("Fusion")      # the one Qt style that looks the same on every desktop
    mode = os.environ.get("PLEVEL_THEME") or QSettings("plevel", "plevel").value("theme", "system")
    theme.install(app, mode)
    icon = QIcon()
    for px in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(tile_pixmap(px))
    app.setWindowIcon(icon)
    win = MainWindow()

    def to_front():
        win.setWindowState(win.windowState() & ~Qt.WindowMinimized)
        win.show()
        win.raise_()
        win.activateWindow()
    one.show_requested.connect(to_front)
    win.show()
    if "--quit-after" in sys.argv:      # used by the build checks: start, draw, leave
        QTimer.singleShot(int(sys.argv[sys.argv.index("--quit-after") + 1]) * 1000, win.close)
    code = app.exec()
    one.release()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
