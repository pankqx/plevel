"""Design tokens, bundled fonts and the Qt stylesheet.

Two looks, light and dark, plus "system", which follows the desktop. The mood is a
spirit level: cool paper or deep slate, one cobalt for actions, yellow-green only for
the level mark, and four solid colours that always mean the same thing:

  CPU coral   GPU teal   memory yellow   VRAM magenta

Call `apply()` to switch. Colours are module globals that change when the theme does,
so always read them as `theme.X` at the moment you use them; never copy them at import.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette

ASSETS = Path(__file__).resolve().parent / "assets"

PALETTES: dict[str, dict[str, str]] = {
    "light": dict(
        BG="#FFFFFF", SURFACE="#EDF2F7", SURFACE2="#F4F7FA", SURFACE3="#DBE5EE", BORDER="#D3DEE8",
        TEXT="#14212E", MUTED="#536678", SUBTLE="#8090A0",
        ACCENT="#2456E6", ACCENT_HOVER="#1A44C2", ACCENT_SOFT="#E2EAFF", ON_ACCENT="#FFFFFF", LINK="#1F4FD8",
        VIAL="#DDF046", VIAL_EDGE="#6E7F0A",
        DANGER="#C4283A", DANGER_SOFT="#FCE8EA", GREEN="#127A4B", AMBER="#8F5B00",
        CODE_BG="#F2F6FA", INLINE_CODE_BG="#E8EEF5", INLINE_CODE_FG="#1C3FA8",
        CPU="#F0512D", GPU="#0A93A8", RAM="#E5A50A", VRAM="#C0308B",
        CPU_SOFT="#FDE6E0", GPU_SOFT="#DDF1F4", RAM_SOFT="#FBF0D3", VRAM_SOFT="#F7E1EF",
        SYN_KEYWORD="#A3217A", SYN_NAME="#1F4FD8", SYN_STRING="#127A4B", SYN_NUMBER="#B83A18",
        SYN_COMMENT="#586A7A", SYN_BUILTIN="#0B7385"),
    "dark": dict(
        BG="#1A2734", SURFACE="#131E29", SURFACE2="#213140", SURFACE3="#2C3F51", BORDER="#31465A",
        TEXT="#EFF5FA", MUTED="#A6B8C8", SUBTLE="#74899C",
        ACCENT="#3A67F0", ACCENT_HOVER="#3058DA", ACCENT_SOFT="#25406F", ON_ACCENT="#FFFFFF", LINK="#93B4FF",
        VIAL="#DDF046", VIAL_EDGE="#8FA01E",
        DANGER="#FF8A93", DANGER_SOFT="#49303C", GREEN="#5FD39B", AMBER="#F2C04C",
        CODE_BG="#131E29", INLINE_CODE_BG="#2A3C4E", INLINE_CODE_FG="#B9CDFF",
        CPU="#F2643F", GPU="#17A3B8", RAM="#CC9610", VRAM="#C94A9C",
        CPU_SOFT="#46343A", GPU_SOFT="#1F414F", RAM_SOFT="#403D33", VRAM_SOFT="#40314A",
        SYN_KEYWORD="#F29BD0", SYN_NAME="#93B4FF", SYN_STRING="#86DDB0", SYN_NUMBER="#FFA98F",
        SYN_COMMENT="#8CA0B2", SYN_BUILTIN="#6FD3E2"),
}

# text colour that stays readable on each solid stat colour
INK = "#101A24"
ON_STAT = {"CPU": INK, "GPU": INK, "RAM": INK, "VRAM": "#FFFFFF"}

MODES = ("system", "light", "dark")
MODE = "system"      # what the user picked
NAME = "light"       # what is on screen: "light" or "dark"

BG = SURFACE = SURFACE2 = SURFACE3 = BORDER = TEXT = MUTED = SUBTLE = ""
ACCENT = ACCENT_HOVER = ACCENT_SOFT = ON_ACCENT = LINK = VIAL = VIAL_EDGE = ""
DANGER = DANGER_SOFT = GREEN = AMBER = CODE_BG = INLINE_CODE_BG = INLINE_CODE_FG = ""

# Corners get rounder as things get bigger, so nesting looks right.
R_SM, R_MD, R_LG, R_XL = 6, 9, 14, 20

UI_FAMILIES = ["Hanken Grotesk", "Inter Variable", "Ubuntu", "Noto Sans", "sans-serif"]
DISPLAY_FAMILIES = ["Bricolage Grotesque", *UI_FAMILIES]
MONO_FAMILIES = ["JetBrains Mono", "Ubuntu Mono", "DejaVu Sans Mono", "monospace"]
UI_CSS = ", ".join(f"'{f}'" for f in UI_FAMILIES[:-1]) + ", sans-serif"
DISPLAY_CSS = ", ".join(f"'{f}'" for f in DISPLAY_FAMILIES[:-1]) + ", sans-serif"
MONO_CSS = ", ".join(f"'{f}'" for f in MONO_FAMILIES[:-1]) + ", monospace"


def system_is_dark() -> bool:
    app = QGuiApplication.instance()
    if app is None:
        return False
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def apply(mode: str = "system") -> str:
    """Make `mode` the current look and return "light" or "dark". Sets colours only;
    `install()` also pushes them into a running application."""
    global MODE, NAME
    MODE = mode if mode in MODES else "system"
    NAME = ("dark" if system_is_dark() else "light") if MODE == "system" else MODE
    globals().update(PALETTES[NAME])
    return NAME


def install(app, mode: str = "system") -> str:
    """Apply a mode to the whole application: title bar, native dialogs and stylesheet."""
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):       # Qt 6.8+: the title bar follows too
        hints.setColorScheme({"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}
                             .get(mode, Qt.ColorScheme.Unknown))
    name = apply(mode)
    pal = QPalette()
    for role, colour in ((QPalette.Window, BG), (QPalette.Base, BG), (QPalette.AlternateBase, SURFACE2),
                         (QPalette.Text, TEXT), (QPalette.WindowText, TEXT), (QPalette.ButtonText, TEXT),
                         (QPalette.Button, SURFACE2), (QPalette.Highlight, ACCENT),
                         (QPalette.HighlightedText, ON_ACCENT), (QPalette.PlaceholderText, MUTED),
                         (QPalette.Link, LINK)):
        pal.setColor(role, QColor(colour))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet())
    return name


apply("light")


def stat(key: str, soft: bool = False) -> str:
    """Colour of a stat: stat("cpu"), stat("vram", soft=True)."""
    return globals()[key.upper() + ("_SOFT" if soft else "")]


def load_fonts() -> None:
    """Register the bundled fonts with Qt (call once per process)."""
    for f in sorted((ASSETS / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))


def font(px: int, weight: int = 400, display: bool = False) -> QFont:
    """A font for hand-painted widgets. Digits keep equal widths so numbers don't jitter."""
    f = QFont()
    f.setFamilies(DISPLAY_FAMILIES if display else UI_FAMILIES)
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(700 if display else weight))
    if hasattr(QFont, "Tag"):
        f.setFeature(QFont.Tag("tnum"), 1)
    return f


def document_css(base_px: int = 15) -> str:
    """Default stylesheet for the rich-text widgets that show chat prose."""
    return f"""
        body, p, li, td, th {{ color: {TEXT}; font-family: {UI_CSS}; font-size: {base_px}px; }}
        p {{ margin-top: 0px; margin-bottom: 12px; line-height: 150%; }}
        h1 {{ font-family: {DISPLAY_CSS}; font-size: {base_px + 9}px; font-weight: 700; margin-top: 20px; margin-bottom: 8px; }}
        h2 {{ font-family: {DISPLAY_CSS}; font-size: {base_px + 5}px; font-weight: 700; margin-top: 18px; margin-bottom: 7px; }}
        h3 {{ font-size: {base_px + 2}px; font-weight: 700; margin-top: 14px; margin-bottom: 5px; }}
        h4, h5, h6 {{ font-size: {base_px}px; font-weight: 700; margin-top: 12px; margin-bottom: 4px; }}
        ul, ol {{ margin-top: 0px; margin-bottom: 12px; }}
        li {{ margin-bottom: 5px; line-height: 150%; }}
        a {{ color: {LINK}; text-decoration: underline; }}
        code {{ font-family: {MONO_CSS}; font-size: {base_px - 2}px; color: {INLINE_CODE_FG};
               background-color: {INLINE_CODE_BG}; }}
        blockquote {{ color: {MUTED}; margin-left: 14px; }}
        th {{ background-color: {SURFACE}; font-weight: 700; }}
        hr {{ color: {BORDER}; }}
    """


def stylesheet() -> str:
    chev = str(ASSETS / "chevron-down.svg").replace("\\", "/")
    tick = str(ASSETS / "check-on.svg").replace("\\", "/")
    return f"""
* {{ font-family: {UI_CSS}; font-size: 14px; outline: none; }}
QWidget {{ color: {TEXT}; }}
QMainWindow, QDialog {{ background-color: {BG}; }}
QLabel {{ background: transparent; }}
QLabel#muted {{ color: {MUTED}; font-size: 13px; }}
QLabel#tiny {{ color: {MUTED}; font-size: 12px; }}
QLabel#title {{ font-weight: 600; font-size: 15px; }}
QLabel#brand {{ font-family: {DISPLAY_CSS}; font-weight: 700; font-size: 19px; }}
QLabel#display {{ font-family: {DISPLAY_CSS}; font-weight: 700; font-size: 32px; }}
QLabel#verdict {{ font-family: {DISPLAY_CSS}; font-weight: 700; font-size: 26px; }}
QLabel#section {{ color: {TEXT}; font-size: 14px; font-weight: 600; }}
QLabel#lang {{ color: {MUTED}; font-size: 12px; font-weight: 500; }}
QLabel#error {{ color: {DANGER}; font-size: 13px; }}

QMenu {{ background-color: {BG}; border: 1px solid {BORDER}; padding: 6px; }}
QMenu::item {{ padding: 8px 26px 8px 14px; border-radius: {R_SM}px; }}
QMenu::item:selected {{ background-color: {SURFACE}; }}
QMenu::item:disabled {{ color: {SUBTLE}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 4px; }}
QToolTip {{ background-color: {TEXT}; color: {BG}; border: none; padding: 6px 9px; }}

/* ---- panels ------------------------------------------------------- */
QFrame#sidebar {{ background-color: {SURFACE}; border: none; }}
QFrame#drawer {{ background-color: {BG}; border: none; border-left: 1px solid {BORDER}; }}
QWidget#canvas {{ background-color: {BG}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget#canvas {{ background-color: {BG}; }}

/* ---- inputs ------------------------------------------------------- */
QLineEdit {{ background-color: {BG}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
            padding: 8px 11px; selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QPlainTextEdit#sysedit {{ background-color: {SURFACE2}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
            padding: 8px 10px; selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QPlainTextEdit#sysedit:focus {{ border: 1px solid {ACCENT}; }}
QPlainTextEdit#composerEdit {{ background: transparent; border: none; padding: 0px;
            selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; font-size: 15px; }}

QComboBox {{ background-color: {SURFACE2}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
            padding: 7px 32px 7px 12px; }}
QComboBox:hover {{ background-color: {SURFACE}; }}
QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({chev}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background-color: {BG}; border: 1px solid {BORDER}; color: {TEXT};
            selection-background-color: {SURFACE}; selection-color: {TEXT}; padding: 4px; outline: none; }}
QComboBox#model {{ background: transparent; border: 1px solid transparent; color: {MUTED}; font-weight: 500; }}
QComboBox#model:hover {{ background-color: {SURFACE}; color: {TEXT}; }}
QComboBox#model:focus {{ border: 1px solid {ACCENT}; }}

/* ---- buttons ------------------------------------------------------ */
QPushButton {{ background-color: {BG}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
              padding: 8px 14px; color: {TEXT}; font-weight: 500; }}
QPushButton:hover {{ background-color: {SURFACE}; }}
QPushButton:pressed {{ background-color: {SURFACE3}; }}
QPushButton:focus {{ border: 1px solid {ACCENT}; }}
QPushButton:disabled {{ color: {SUBTLE}; background-color: {SURFACE2}; }}
QPushButton::menu-indicator {{ image: none; width: 0px; }}
QPushButton#primary {{ background-color: {ACCENT}; border: 1px solid {ACCENT}; color: {ON_ACCENT};
              font-weight: 600; padding: 9px 14px; }}
QPushButton#primary:hover {{ background-color: {ACCENT_HOVER}; border: 1px solid {ACCENT_HOVER}; }}
QPushButton#primary:focus {{ border: 1px solid {TEXT}; }}
QPushButton#link {{ background: transparent; border: none; color: {LINK}; padding: 4px 0px; text-align: left; }}
QPushButton#link:hover, QPushButton#link:focus {{ text-decoration: underline; }}

QCheckBox, QRadioButton {{ spacing: 10px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid {SUBTLE};
              background-color: {SURFACE2}; border-radius: 5px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover, QCheckBox::indicator:focus,
QRadioButton::indicator:focus {{ border: 1px solid {ACCENT}; }}
QCheckBox::indicator:checked {{ background-color: {ACCENT}; border: 1px solid {ACCENT}; image: url({tick}); }}
QRadioButton::indicator:checked {{ background-color: {ON_ACCENT}; border: 5px solid {ACCENT}; width: 8px; height: 8px; }}

/* ---- lists -------------------------------------------------------- */
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ padding: 8px 11px; border-radius: {R_MD}px; margin: 1px 0px; color: {TEXT}; }}
QListWidget::item:hover {{ background-color: {BG}; }}
QListWidget::item:selected {{ background-color: {SURFACE3}; color: {TEXT}; }}
QListWidget::item:disabled {{ background: transparent; color: {MUTED}; padding: 12px 11px 4px 11px; }}

/* ---- slider / progress -------------------------------------------- */
QSlider::groove:horizontal {{ height: 6px; background: {SURFACE3}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {BG}; border: 2px solid {ACCENT}; width: 14px; height: 14px;
              margin: -6px 0; border-radius: 9px; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT_SOFT}; }}
QProgressBar {{ background-color: {SURFACE3}; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 3px; }}

/* ---- scrollbars --------------------------------------------------- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {SURFACE3}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {SUBTLE}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {SURFACE3}; border-radius: 3px; min-width: 36px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}

/* ---- chat pieces -------------------------------------------------- */
QFrame#userBubble {{ background-color: {ACCENT_SOFT}; border: none; border-radius: {R_LG}px; }}
QFrame#codecard {{ background-color: {CODE_BG}; border: none; border-radius: {R_LG}px; }}
QFrame#userBubble QFrame#codecard {{ background-color: {BG}; border-radius: {R_MD}px; }}
QFrame#doccard {{ background-color: {BG}; border: 1px solid {BORDER}; border-radius: {R_LG}px; }}
QFrame#filecard {{ background-color: {SURFACE}; border: none; border-radius: {R_LG}px; }}
QFrame#chip {{ background-color: {SURFACE}; border: none; border-radius: {R_MD}px; }}
QFrame#errorcard {{ background-color: {DANGER_SOFT}; border: none; border-radius: {R_LG}px; }}
QFrame#errorcard QLabel {{ color: {DANGER}; }}
QTextBrowser, QTextEdit {{ background: transparent; border: none; selection-background-color: {ACCENT};
              selection-color: {ON_ACCENT}; }}
QTableWidget {{ background-color: {BG}; color: {TEXT}; border: 1px solid {BORDER};
              border-radius: {R_MD}px; outline: none; }}
QTableWidget::item {{ padding: 6px 8px; border: none; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background-color: {SURFACE2}; color: {MUTED}; border: none;
              border-bottom: 1px solid {BORDER}; padding: 8px; font-weight: 600; }}
QTableCornerButton::section {{ background: {SURFACE2}; border: none; }}
"""
