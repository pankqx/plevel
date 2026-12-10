"""Design tokens, bundled fonts and the Qt stylesheet.

Two looks:
  classic    deep blue-black canvas, a violet-to-cyan gradient, rounded corners
  overclock  the OVERCLOCK skin of the Roamsa desktop (github.com/pankqx/ubuntu-crazy):
             near-black, one neon (ice, toxic or crimson), sharp 2 px corners,
             hairline neon borders, no gradients

`detect_skin()` follows the desktop: if ~/.config/roamsa/settings.json says
the OVERCLOCK skin is on, Plevel wears the same neon. PLEVEL_SKIN overrides it
(classic, overclock-ice, overclock-toxic, overclock-crimson). Call
`apply_skin()` before building any widget; colours are read at build time.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"

# ---- palettes ------------------------------------------------------------
SKINS: dict[str, dict] = {
    "classic": dict(
        BG="#0b0d12", SURFACE="#10131a", SURFACE2="#161a23", SURFACE3="#1d2230", BORDER="#232a3b",
        TEXT="#e8ebf2", MUTED="#7b8499", SUBTLE="#4b5368", ACCENT="#7c6cff", ACCENT2="#22d3ee",
        DANGER="#ff6b81", GREEN="#4ade80", AMBER="#fbbf24", CODE_BG="#0d1017",
        INLINE_CODE_BG="#1a2030", INLINE_CODE_FG="#9ee7ff", ON_ACCENT="#ffffff",
        R_SM=8, R_MD=12, R_LG=14, R_XL=18, NEON=False),
    "overclock-ice": dict(
        BG="#03060A", SURFACE="#08101A", SURFACE2="#0D1826", SURFACE3="#132236", BORDER="#123447",
        TEXT="#DCF9FF", MUTED="#7397AC", SUBTLE="#2A3D4E", ACCENT="#00E5FF", ACCENT2="#FFB020",
        DANGER="#FF3B6B", GREEN="#00E5FF", AMBER="#FFB020", CODE_BG="#050A11",
        INLINE_CODE_BG="#0D1826", INLINE_CODE_FG="#00E5FF", ON_ACCENT="#03060A",
        R_SM=2, R_MD=2, R_LG=3, R_XL=3, NEON=True),
    "overclock-toxic": dict(
        BG="#040603", SURFACE="#0A0F07", SURFACE2="#121A0C", SURFACE3="#1A2512", BORDER="#2B3D18",
        TEXT="#F1FFD9", MUTED="#8CA06A", SUBTLE="#2F3A22", ACCENT="#C6FF00", ACCENT2="#FF2BD6",
        DANGER="#FF3B3B", GREEN="#C6FF00", AMBER="#FF2BD6", CODE_BG="#060904",
        INLINE_CODE_BG="#121A0C", INLINE_CODE_FG="#C6FF00", ON_ACCENT="#040603",
        R_SM=2, R_MD=2, R_LG=3, R_XL=3, NEON=True),
    "overclock-crimson": dict(
        BG="#060304", SURFACE="#120809", SURFACE2="#1C0C0F", SURFACE3="#261116", BORDER="#4A1820",
        TEXT="#FFE6EA", MUTED="#A8767E", SUBTLE="#432228", ACCENT="#FF1E3C", ACCENT2="#FF7A1A",
        DANGER="#FF0050", GREEN="#C9CED6", AMBER="#FF7A1A", CODE_BG="#0A0405",
        INLINE_CODE_BG="#1C0C0F", INLINE_CODE_FG="#FF7A1A", ON_ACCENT="#060304",
        R_SM=2, R_MD=2, R_LG=3, R_XL=3, NEON=True),
}

SKIN = "classic"
BG = SURFACE = SURFACE2 = SURFACE3 = BORDER = TEXT = MUTED = SUBTLE = ""
ACCENT = ACCENT2 = DANGER = GREEN = AMBER = CODE_BG = INLINE_CODE_BG = INLINE_CODE_FG = ON_ACCENT = ""
R_SM = R_MD = R_LG = R_XL = 0
NEON = False
GRADIENT = GRADIENT_HOVER = ""


def _rgba(hex_colour: str, alpha: int) -> str:
    h = hex_colour.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def detect_skin() -> str:
    """PLEVEL_SKIN, else the Roamsa desktop's skin and neon, else classic."""
    env = os.environ.get("PLEVEL_SKIN", "").strip().lower()
    if env in SKINS:
        return env
    cfg = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "roamsa" / "settings.json"
    try:
        data = json.loads(cfg.read_text())
    except (OSError, ValueError):
        return "classic"
    if data.get("skin", "overclock") == "bauhaus":
        return "classic"
    name = f"overclock-{data.get('neon', 'ice')}"
    return name if name in SKINS else "overclock-ice"


def apply_skin(name: str = "classic") -> str:
    """Make `name` the current look (module-level colour tokens)."""
    global SKIN, GRADIENT, GRADIENT_HOVER
    name = name if name in SKINS else "classic"
    globals().update(SKINS[name])
    SKIN = name
    if NEON:
        # OVERCLOCK has no gradients: a flat neon, brighter on hover
        GRADIENT = ACCENT
        GRADIENT_HOVER = ACCENT2
    else:
        GRADIENT = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ACCENT}, stop:1 {ACCENT2})"
        GRADIENT_HOVER = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #9084ff, stop:1 #5ce1f2)"
    return name


apply_skin("classic")

UI_FALLBACK = '"Inter Variable", "Inter", "Ubuntu", "Cantarell", "Noto Sans", sans-serif'
MONO_FALLBACK = '"JetBrains Mono", "Fira Code", "Ubuntu Mono", "DejaVu Sans Mono", monospace'
MONO_CSS = "'JetBrains Mono', 'Fira Code', 'Ubuntu Mono', 'DejaVu Sans Mono', monospace"
UI_CSS = "'Inter Variable', 'Inter', 'Ubuntu', 'Cantarell', 'Noto Sans', sans-serif"


def load_fonts() -> None:
    """Register the bundled fonts with Qt (safe to call once per process)."""
    from PySide6.QtGui import QFontDatabase
    for f in sorted((ASSETS / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))


def chevron_path() -> str:
    return str(ASSETS / "chevron-down.svg")


def document_css(base_px: int = 14) -> str:
    """Default stylesheet for the rich-text widgets that show chat prose."""
    return f"""
        body, p, li, td, th {{ color: {TEXT}; font-family: {UI_CSS}; font-size: {base_px}px; }}
        p {{ margin-top: 0px; margin-bottom: 11px; line-height: 155%; }}
        h1 {{ font-size: {base_px + 8}px; font-weight: 700; margin-top: 20px; margin-bottom: 9px; }}
        h2 {{ font-size: {base_px + 4}px; font-weight: 700; margin-top: 18px; margin-bottom: 8px; }}
        h3 {{ font-size: {base_px + 2}px; font-weight: 700; margin-top: 14px; margin-bottom: 6px; }}
        h4, h5, h6 {{ font-size: {base_px}px; font-weight: 700; margin-top: 12px; margin-bottom: 4px; }}
        ul, ol {{ margin-top: 0px; margin-bottom: 11px; }}
        li {{ margin-bottom: 5px; line-height: 155%; }}
        a {{ color: {ACCENT2}; text-decoration: none; }}
        code {{ font-family: {MONO_CSS}; font-size: {base_px - 1}px; color: {INLINE_CODE_FG};
               background-color: {INLINE_CODE_BG}; }}
        blockquote {{ color: {MUTED}; margin-left: 14px; }}
        th {{ background-color: {SURFACE3}; font-weight: 700; }}
        hr {{ color: {BORDER}; }}
    """


def stylesheet() -> str:
    chev = chevron_path().replace("\\", "/")
    return f"""
* {{ font-family: {UI_FALLBACK}; font-size: 14px; outline: none; }}
QWidget {{ color: {TEXT}; }}
QMainWindow, QDialog {{ background-color: {BG}; }}
QLabel {{ background: transparent; }}
QLabel#muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#tiny {{ color: {MUTED}; font-size: 11px; }}
QLabel#heading {{ font-weight: 700; font-size: 13px; color: {TEXT}; }}
QLabel#title {{ font-weight: 700; font-size: 15px; }}
QLabel#section {{ color: {SUBTLE}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}

QMenuBar {{ background-color: {BG}; color: {MUTED}; padding: 2px 6px; }}
QMenuBar::item {{ padding: 5px 10px; border-radius: {R_SM}px; background: transparent; }}
QMenuBar::item:selected {{ background-color: {SURFACE2}; color: {TEXT}; }}
QMenu {{ background-color: {SURFACE2}; border: 1px solid {BORDER}; padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 14px; border-radius: {R_SM}px; }}
QMenu::item:selected {{ background-color: {SURFACE3}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}
QToolTip {{ background-color: {SURFACE3}; color: {TEXT}; border: 1px solid {BORDER};
           padding: 6px 8px; border-radius: {R_SM}px; }}
QStatusBar {{ background: transparent; }}

/* ---- panels -------------------------------------------------------- */
QFrame#sidebar {{ background-color: {SURFACE}; border: none; border-right: 1px solid {BORDER}; }}
QFrame#sidebar QWidget {{ background-color: transparent; }}
QFrame#drawer {{ background-color: {SURFACE}; border: none; border-left: 1px solid {BORDER}; }}
QFrame#drawer QWidget {{ background-color: transparent; }}
QWidget#header {{ background-color: transparent; }}
QWidget#canvas {{ background-color: {BG}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}

/* ---- inputs ------------------------------------------------------- */
QLineEdit {{ background-color: {SURFACE2}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
            padding: 8px 12px; selection-background-color: {ACCENT}; }}
QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QPlainTextEdit#sysedit {{ background-color: {SURFACE2}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
            padding: 8px 10px; selection-background-color: {ACCENT}; }}
QPlainTextEdit#sysedit:focus {{ border: 1px solid {ACCENT}; }}

QFrame#composer {{ background-color: {SURFACE}; border: 1px solid {BORDER}; border-radius: {R_XL}px; }}
QFrame#composer[focused="true"] {{ border: 1px solid {ACCENT}; }}
QPlainTextEdit#composerEdit {{ background: transparent; border: none; padding: 4px 4px;
            selection-background-color: {ACCENT}; font-size: 15px; }}

QComboBox {{ background-color: {SURFACE2}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
            padding: 7px 34px 7px 14px; }}
QComboBox:hover {{ border: 1px solid {SUBTLE}; }}
QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 28px; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({chev}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background-color: {SURFACE2}; border: 1px solid {BORDER};
            selection-background-color: {SURFACE3}; padding: 4px; outline: none; }}

/* ---- buttons ------------------------------------------------------ */
QPushButton {{ background-color: {SURFACE2}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
              padding: 7px 14px; color: {TEXT}; }}
QPushButton:hover {{ border: 1px solid {SUBTLE}; background-color: {SURFACE3}; }}
QPushButton:pressed {{ background-color: {SURFACE}; }}
QPushButton:disabled {{ color: {SUBTLE}; background-color: {SURFACE}; }}
QPushButton::menu-indicator {{ image: url({chev}); width: 10px; height: 10px;
              subcontrol-position: right center; right: 10px; }}
QPushButton#primary {{ background: {GRADIENT}; border: none; color: {ON_ACCENT}; font-weight: 700;
              padding: 10px 14px; border-radius: {R_MD}px; }}
QPushButton#primary:hover {{ background: {GRADIENT_HOVER}; }}
QPushButton#ghost {{ background: transparent; border: none; color: {MUTED}; padding: 5px 9px;
              border-radius: {R_SM}px; font-size: 12px; }}
QPushButton#ghost:hover {{ background-color: {SURFACE2}; color: {TEXT}; }}
QPushButton#icon {{ background: transparent; border: none; color: {MUTED}; padding: 6px 10px;
              border-radius: {R_MD}px; font-size: 16px; }}
QPushButton#icon:hover {{ background-color: {SURFACE2}; color: {TEXT}; }}
QPushButton#icon:checked {{ background-color: {SURFACE3}; color: {TEXT}; }}
QPushButton#pill {{ background-color: {SURFACE2}; border: 1px solid {BORDER}; border-radius: {R_MD}px;
              padding: 7px 28px 7px 14px; }}
QPushButton#send {{ background: {GRADIENT}; border: none; border-radius: {R_XL}px; color: {ON_ACCENT};
              font-size: 18px; font-weight: 700; padding: 0px; }}
QPushButton#send:hover {{ background: {GRADIENT_HOVER}; }}
QPushButton#send:disabled {{ background: {SURFACE3}; color: {SUBTLE}; }}
QPushButton#send[busy="true"] {{ background: {DANGER}; }}
QPushButton#attach {{ background: transparent; border: 1px solid {BORDER}; color: {MUTED};
              border-radius: {R_LG}px; padding: 5px 12px; font-size: 12px; }}
QPushButton#attach:hover {{ color: {TEXT}; border: 1px solid {SUBTLE}; }}
QPushButton#rate {{ border-radius: {R_MD}px; padding: 8px 16px; font-weight: 700; }}
QPushButton#rate[kind="pass"]:hover {{ border: 1px solid {GREEN}; color: {GREEN}; }}
QPushButton#rate[kind="partial"]:hover {{ border: 1px solid {AMBER}; color: {AMBER}; }}
QPushButton#rate[kind="fail"]:hover {{ border: 1px solid {DANGER}; color: {DANGER}; }}
QPushButton#rate[chosen="true"][kind="pass"] {{ background-color: rgba(74,222,128,40); border: 1px solid {GREEN}; color: {GREEN}; }}
QPushButton#rate[chosen="true"][kind="partial"] {{ background-color: rgba(251,191,36,40); border: 1px solid {AMBER}; color: {AMBER}; }}
QPushButton#rate[chosen="true"][kind="fail"] {{ background-color: rgba(255,107,129,40); border: 1px solid {DANGER}; color: {DANGER}; }}

/* ---- lists -------------------------------------------------------- */
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ padding: 9px 12px; border-radius: {R_MD}px; margin: 1px 0px; color: {MUTED}; }}
QListWidget::item:hover {{ background-color: {SURFACE2}; color: {TEXT}; }}
QListWidget::item:selected {{ background-color: {SURFACE3}; color: {TEXT}; }}
QListWidget::item:disabled {{ background: transparent; color: {SUBTLE}; font-size: 11px;
              font-weight: 700; padding: 12px 12px 4px 12px; }}

/* ---- slider / progress --------------------------------------------- */
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: {R_SM}px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 14px; height: 14px; margin: -5px 0;
              border-radius: {R_SM}px; }}
QSlider::sub-page:horizontal {{ background: {GRADIENT}; border-radius: {R_SM}px; }}
QProgressBar {{ background-color: {SURFACE3}; border: none; border-radius: {R_SM}px; max-height: 4px; }}
QProgressBar::chunk {{ background-color: {GREEN}; border-radius: {R_SM}px; }}

/* ---- scrollbars --------------------------------------------------- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {SURFACE3}; border-radius: {R_SM}px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {SUBTLE}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {SURFACE3}; border-radius: {R_SM}px; min-width: 36px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}

/* ---- chat pieces -------------------------------------------------- */
QFrame#userBubble {{ background: transparent; border: none; }}
QFrame#userBubble QWidget {{ background: transparent; }}
QFrame#userBubble QFrame#codecard {{ background-color: rgba(8,10,16,170); border: 1px solid rgba(255,255,255,26); }}
QFrame#codecard {{ background-color: {CODE_BG}; border: 1px solid {BORDER}; border-radius: {R_LG}px; }}
QFrame#codecard QWidget {{ background: transparent; }}
QFrame#doccard {{ background-color: {SURFACE}; border: 1px solid {BORDER}; border-radius: {R_LG}px; }}
QFrame#doccard QWidget {{ background: transparent; }}
QFrame#errorcard {{ background-color: rgba(255,107,129,28); border: 1px solid rgba(255,107,129,110);
              border-radius: {R_LG}px; }}
QFrame#errorcard QWidget {{ background: transparent; }}
QFrame#suggest {{ background-color: {SURFACE}; border: 1px solid {BORDER}; border-radius: {R_LG}px; }}
QFrame#suggest:hover {{ background-color: {SURFACE2}; border: 1px solid {ACCENT}; }}
QFrame#suggest QLabel {{ background: transparent; }}
QTextBrowser {{ background: transparent; border: none; selection-background-color: {ACCENT};
              selection-color: {ON_ACCENT}; }}
QTextEdit {{ background: transparent; border: none; selection-background-color: {ACCENT}; }}
QTableWidget {{ background-color: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER};
              border-radius: {R_MD}px; outline: none; }}
QTableWidget::item {{ padding: 6px 8px; border: none; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background-color: {SURFACE}; color: {MUTED}; border: none;
              border-bottom: 1px solid {BORDER}; padding: 8px; font-weight: bold; }}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}
""" + (_neon_extras() if NEON else "")


def _neon_extras() -> str:
    """OVERCLOCK: hairline neon edges, lit selections, caps for small labels."""
    glow = _rgba(ACCENT, 40)
    edge = _rgba(ACCENT, 110)
    return f"""
QLabel#section {{ color: {ACCENT}; letter-spacing: 2px; }}
QFrame#sidebar QPushButton#primary {{ background-color: {ACCENT}; color: {ON_ACCENT}; border: none; }}
QFrame#sidebar QPushButton#primary:hover {{ background-color: {ACCENT2}; color: {ON_ACCENT}; }}
QLabel#title {{ color: {ACCENT}; letter-spacing: 1px; }}
QFrame#sidebar {{ border-right: 1px solid {edge}; }}
QFrame#drawer {{ border-left: 1px solid {edge}; }}
QFrame#composer {{ border: 1px solid {edge}; }}
QFrame#composer[focused="true"] {{ border: 1px solid {ACCENT}; background-color: {SURFACE2}; }}
QListWidget::item:selected {{ background-color: {glow}; color: {ACCENT}; border-left: 3px solid {ACCENT}; }}
QListWidget::item:hover {{ color: {ACCENT}; }}
QPushButton:hover {{ border: 1px solid {ACCENT}; color: {ACCENT}; background-color: {glow}; }}
QPushButton#primary:hover, QPushButton#send:hover {{ color: {ON_ACCENT}; }}
QPushButton#icon:checked {{ color: {ACCENT}; background-color: {glow}; }}
QComboBox:hover {{ border: 1px solid {ACCENT}; }}
QFrame#codecard {{ border: 1px solid {edge}; border-left: 3px solid {ACCENT}; }}
QFrame#suggest:hover {{ background-color: {glow}; }}
QSlider::handle:horizontal {{ background: {ACCENT}; border-radius: 0px; width: 8px; margin: -6px 0; }}
QProgressBar::chunk {{ background-color: {ACCENT}; }}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {ACCENT}; }}
QToolTip {{ border: 1px solid {ACCENT}; }}
QHeaderView::section {{ color: {ACCENT}; }}
"""
