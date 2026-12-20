import os
import sys

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from . import APP_NAME
from .main_window import MainWindow
from . import theme


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("plevel")
    theme.load_fonts()
    app.setStyle("Fusion")      # the one Qt style that looks the same on every desktop
    mode = os.environ.get("PLEVEL_THEME") or QSettings("plevel", "plevel").value("theme", "system")
    theme.install(app, mode)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
