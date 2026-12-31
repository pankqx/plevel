"""Chat widgets: auto-height prose, code cards, message bubbles, welcome page.

Every message is made of real widgets (not one big HTML page), so long lines
wrap, code blocks get their own Copy/Save buttons, and a streaming reply only
re-renders the piece that is changing.
"""

from __future__ import annotations

import html
import math
import re
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFontMetricsF, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QSizePolicy,
    QStackedLayout, QTextBrowser, QTextEdit, QVBoxLayout, QWidget,
)

from . import icons, motion, theme
from .art import Plant
from .controls import ElidedLabel, IconButton, mix
from .job_view import FileCard, StepList
from .progress import Progress
from .render import highlight_html, md_to_html, split_segments, suggest_filename
from .system import home
from .work_view import WorkView


def caret_html() -> str:
    return f'<span style="color:{theme.ACCENT};"> ▍</span>'


COLUMN_MAX = 800


def lang_name(lang: str) -> str:
    """"python" -> "Python", "js" -> "JavaScript"."""
    known = {"js": "JavaScript", "javascript": "JavaScript", "ts": "TypeScript", "typescript": "TypeScript",
             "html": "HTML", "css": "CSS", "json": "JSON", "sql": "SQL", "yaml": "YAML", "yml": "YAML",
             "sh": "Shell", "bash": "Bash", "cpp": "C++", "csharp": "C#", "php": "PHP", "xml": "XML",
             "jsx": "JSX", "tsx": "TSX", "toml": "TOML"}
    return known.get(lang, lang.capitalize() or "Code")


class CopyButton(IconButton):
    """Copies text and shows a tick for a moment."""

    def __init__(self, text: str, get_text, tip: str = "", on: str = "BG", flush: bool = False):
        super().__init__("copy", tip, text, size=30, on=on, flush=flush)
        self.label, self.get_text = text, get_text
        self._back = QTimer(self)
        self._back.setSingleShot(True)
        self._back.setInterval(1400)
        self._back.timeout.connect(self._reset)
        self.clicked.connect(self._copy)

    def _copy(self):
        QApplication.clipboard().setText(self.get_text())
        self.icon_name = "check"
        self.setText("Copied")
        self._back.start()

    def _reset(self):
        self.icon_name = "copy"
        self.setText(self.label)


# ------------------------------------------------------------------ text
class AutoBrowser(QTextBrowser):
    """Rich-text view that is exactly as tall as its content and wraps to its width."""

    def __init__(self, max_height: int = 0, css: str | None = None, parent=None):
        super().__init__(parent)
        self.max_height = max_height
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setLineWrapMode(QTextEdit.WidgetWidth)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.document().setDocumentMargin(0)
        self.viewport().setAutoFillBackground(False)
        pal = self.viewport().palette()
        pal.setColor(QPalette.Base, Qt.transparent)
        pal.setColor(QPalette.Window, Qt.transparent)
        self.viewport().setPalette(pal)
        if css:
            self.document().setDefaultStyleSheet(css)
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        self.anchorClicked.connect(lambda url: QDesktopServices.openUrl(url))
        self.setFixedHeight(22)

    def _fit(self, *_):
        h = int(math.ceil(self.document().size().height())) + 2
        if self.max_height and h > self.max_height:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            h = self.max_height
        else:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        if h != self.height():
            self.setFixedHeight(h)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def wheelEvent(self, e):
        if self.max_height and self.verticalScrollBar().maximum() > 0:
            super().wheelEvent(e)
        else:
            e.ignore()  # let the chat scroll instead


# ----------------------------------------------------------------- cards
class _CardBase(QFrame):
    def __init__(self, object_name: str, user_text: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.raw = ""
        self.lang = ""
        self.user_text = user_text
        on = "CODE_BG" if object_name == "codecard" else "BG"
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(18, 6, 8, 16)
        self.lay.setSpacing(4)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(2)
        self.label = QLabel("")
        self.label.setObjectName("lang")
        head.addWidget(self.label)
        head.addStretch(1)
        self.save_btn = IconButton("download", "Save to a file", "Save", size=30, on=on)
        self.save_btn.clicked.connect(self._save)
        self.copy_btn = CopyButton("Copy", lambda: self.raw, on=on)
        head.addWidget(self.save_btn)
        head.addWidget(self.copy_btn)
        self.lay.addLayout(head)

    def add_body(self, body: QWidget):
        wrap = QHBoxLayout()
        wrap.setContentsMargins(0, 0, 10, 0)
        wrap.addWidget(body)
        self.lay.addLayout(wrap)

    def _save(self):
        name = suggest_filename(self.lang, self.user_text)
        path, _ = QFileDialog.getSaveFileName(self, "Save file", str(home() / name))
        if path:
            Path(path).write_text(self.raw, encoding="utf-8")


class CodeCard(_CardBase):
    def __init__(self, user_text: str = "", max_height: int = 0, parent=None):
        super().__init__("codecard", user_text, parent)
        self.body = AutoBrowser(max_height)
        self.add_body(self.body)

    def set_code(self, code: str, lang: str):
        if (code, lang) == (self.raw, self.lang):
            return
        self.raw, self.lang = code, lang
        self.label.setText(lang_name(lang))
        self.body.setHtml(highlight_html(code, lang))


class DocCard(_CardBase):
    """A ```markdown block: shown as a formatted document, Copy gives the raw Markdown."""

    def __init__(self, user_text: str = "", base_px: int = 15, parent=None):
        super().__init__("doccard", user_text, parent)
        self.lang = "md"
        self.body = AutoBrowser(0, theme.document_css(base_px))
        self.add_body(self.body)
        self.label.setText("Markdown document")

    def set_doc(self, text: str, caret: bool = False):
        if text == self.raw and not caret:
            return
        self.raw = text
        self.body.setHtml(md_to_html(text, caret_html() if caret else ""))


def link_sources(text: str, links: dict[int, str]) -> str:
    """Make [1] and [2, 3] open their web page. Code is left alone."""
    if not links:
        return text

    def one(m):
        nums = [int(n) for n in re.findall(r"\d+", m.group(0))]
        if not all(n in links for n in nums):
            return m.group(0)
        return " ".join(f'<a href="{html.escape(links[n], quote=True)}">[{n}]</a>' for n in nums)

    parts = re.split(r"(`[^`]*`)", text)
    return "".join(p if p.startswith("`") else re.sub(r"\[\d+(?:\s*,\s*\d+)*\](?!\()", one, p) for p in parts)


# ------------------------------------------------------------- segments
class SegmentView(QWidget):
    """Shows one message body as a stack of prose / code / document widgets."""

    def __init__(self, user_text: str = "", code_max_height: int = 0, base_px: int = 15, parent=None):
        super().__init__(parent)
        self.user_text = user_text
        self.code_max_height = code_max_height
        self.base_px = base_px
        self.css = theme.document_css(base_px)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(14)
        self.widgets: list[QWidget] = []
        self.kinds: list[str] = []
        self.keys: list[tuple | None] = []
        self.links: dict[int, str] = {}         # source number -> web address

    def update_text(self, text: str, caret: bool = False):
        segs = split_segments(text)
        for i, seg in enumerate(segs):
            last = i == len(segs) - 1
            car = caret and last
            key = (seg.kind, seg.body, seg.lang, car, len(self.links))
            if i < len(self.widgets) and self.kinds[i] == seg.kind:
                if self.keys[i] != key:
                    self._apply(self.widgets[i], seg, car)
                    self.keys[i] = key
                continue
            self._truncate(i)
            w = self._make(seg.kind)
            self.lay.addWidget(w)
            self.widgets.append(w)
            self.kinds.append(seg.kind)
            self.keys.append(key)
            self._apply(w, seg, car)
        self._truncate(len(segs))

    def _make(self, kind: str) -> QWidget:
        if kind == "code":
            return CodeCard(self.user_text, self.code_max_height)
        if kind == "doc":
            return DocCard(self.user_text, self.base_px)
        return AutoBrowser(0, self.css)

    def _apply(self, w: QWidget, seg, caret: bool):
        if seg.kind == "code":
            w.set_code(seg.body, seg.lang)
        elif seg.kind == "doc":
            w.set_doc(seg.body, caret)
        else:
            w.setHtml(md_to_html(link_sources(seg.body, self.links), caret_html() if caret else ""))

    def _truncate(self, n: int):
        while len(self.widgets) > n:
            w = self.widgets.pop()
            self.kinds.pop()
            self.keys.pop()
            self.lay.removeWidget(w)
            w.setParent(None)
            w.deleteLater()

    def code_blocks(self) -> list[str]:
        return [w.raw for w in self.widgets if isinstance(w, (CodeCard, DocCard))]


# ------------------------------------------------------------- messages
class UserMessage(QWidget):
    def __init__(self, text: str, base_px: int = 15, parent=None, meta: dict | None = None):
        super().__init__(parent)
        self.raw = text
        self.files = ", ".join((meta or {}).get("files") or [])
        self.has_code = "```" in text
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        self.bubble = QFrame()
        self.bubble.setObjectName("userBubble")
        bl = QVBoxLayout(self.bubble)
        bl.setContentsMargins(16, 10, 16, 4)   # the line height adds space below
        self.view = SegmentView(user_text=text, code_max_height=240, base_px=base_px)
        bl.addWidget(self.view)
        if self.files:
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 8)
            line.setSpacing(7)
            pic = QLabel()
            pic.setPixmap(icons.pixmap("file-text", theme.MUTED, 15, 2.0))
            line.addWidget(pic)
            name = ElidedLabel(self.files)
            name.setObjectName("tiny")
            line.addWidget(name, 1)
            bl.addLayout(line)
        row.addWidget(self.bubble)
        self.view.update_text(text)
        self.base_px = base_px

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_width()

    def _fit_width(self):
        max_w = max(int(self.width() * 0.84), 160)
        if self.has_code:
            w = max_w
        else:
            fm = QFontMetricsF(theme.font(self.base_px))
            longest = max((fm.horizontalAdvance(line) for line in self.raw.split("\n")), default=40)
            if self.files:
                longest = max(longest, QFontMetricsF(theme.font(12)).horizontalAdvance(self.files) + 28)
            w = min(max_w, math.ceil(longest) + 32 + 6)
        self.bubble.setFixedWidth(max(w, 60))


class AssistantMessage(QWidget):
    regenerate_requested = Signal()
    save_requested = Signal(str, str)       # format, text

    def __init__(self, model: str, user_text: str = "", base_px: int = 15, parent=None):
        super().__init__(parent)
        self.raw = ""
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        self.work = WorkView()
        col.addWidget(self.work)
        self.steps = StepList()
        col.addWidget(self.steps)
        self.view = SegmentView(user_text=user_text, base_px=base_px)
        col.addWidget(self.view)
        self.sources = AutoBrowser(0, theme.document_css(13))
        self.sources.hide()
        col.addWidget(self.sources)
        self.file_card = FileCard()
        col.addWidget(self.file_card)

        self.actions = QWidget()
        al = QHBoxLayout(self.actions)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(18)
        self.copy_btn = CopyButton("Copy", lambda: self.raw, "Copy the whole answer", flush=True)
        self.regen_btn = IconButton("rotate-ccw", "Ask again with the same question", "Try again", size=30, flush=True)
        self.regen_btn.clicked.connect(self.regenerate_requested)
        self.save_btn = IconButton("download", "Save this answer as a file", "Save as", size=30, flush=True)
        self.save_btn.clicked.connect(self._save_menu)
        self.name = ElidedLabel(model)
        self.name.setObjectName("tiny")
        al.addWidget(self.copy_btn)
        al.addWidget(self.save_btn)
        al.addWidget(self.regen_btn)
        al.addStretch(1)
        al.addWidget(self.name)
        col.addWidget(self.actions)
        self.actions.setVisible(False)
        self.work.hide()

    def _save_menu(self):
        menu = QMenu(self)
        for kind, label in (("word", "Word document (.docx)"), ("slides", "Presentation (.pptx)"),
                            ("pdf", "PDF"), ("markdown", "Markdown (.md)")):
            menu.addAction(label, lambda k=kind: self.save_requested.emit(k, self.raw))
        menu.popup(self.save_btn.mapToGlobal(self.save_btn.rect().bottomLeft()))

    def set_meta(self, meta: dict | None, live: bool = False):
        """How the answer was made: its steps, its sources and the file that came out."""
        meta = meta or {}
        self.steps.show_steps(meta.get("steps") or [], live)
        if live:
            return
        if meta.get("by") or meta.get("model"):
            self.name.setText(meta.get("by") or meta["model"])
        sources = meta.get("sources") or []
        self.view.links = {i: s["url"] for i, s in enumerate(sources, 1)}
        if sources:
            rows = "".join(f'<p style="margin-bottom:3px;">[{i}] <a href="{html.escape(s["url"], quote=True)}">'
                           f'{html.escape(s["title"][:110])}</a></p>' for i, s in enumerate(sources, 1))
            self.sources.setHtml(f"<p style='margin-bottom:4px;'><b>Sources</b></p>{rows}")
        self.sources.setVisible(bool(sources))
        self.file_card.show_file(meta.get("file"))

    def set_text(self, text: str, streaming: bool):
        self.raw = text
        self.view.update_text(text, caret=streaming)
        if streaming:
            self.work.show()
            self.work.show_work(self.steps.steps, text.strip())
        elif self.work.progress is not None:
            self.work.end()
            self.work.hide()
        self.actions.setVisible(not streaming and bool(text.strip()))

    def set_regen_visible(self, visible: bool):
        self.regen_btn.setVisible(visible)


class ErrorCard(QFrame):
    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setObjectName("errorcard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.label)


# -------------------------------------------------------------- welcome
class StarterRow(QAbstractButton):
    """One way to begin: a line drawing, what it does, and an arrow that appears on hover."""

    def __init__(self, title: str, subtitle: str, icon: str, parent=None):
        super().__init__(parent)
        self.title, self.subtitle, self.icon_name = title, subtitle, icon
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedHeight(58)
        self.setAccessibleName(f"{title}. {subtitle}")
        self.hover = motion.Glide(self, 0.0, motion.FAST)

    def enterEvent(self, e):
        self.hover.to(1.0)

    def leaveEvent(self, e):
        self.hover.to(0.0)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = self.hover.value
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(theme.LINK), 1.5) if self.hasFocus() else Qt.NoPen)
        p.setBrush(mix(theme.BG, theme.SURFACE2, 1.0 if self.isDown() else k))
        p.drawRoundedRect(r, theme.R_LG, theme.R_LG)
        icons.paint(p, self.icon_name, 14, 17, 24, theme.LINK)
        p.setPen(QColor(theme.TEXT))
        p.setFont(theme.font(15, 600))
        p.drawText(QRectF(56, 8, self.width() - 96, 22), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setPen(QColor(theme.MUTED))
        p.setFont(theme.font(13))
        p.drawText(QRectF(56, 29, self.width() - 96, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.subtitle, Qt.ElideRight, self.width() - 96))
        if k > 0:
            p.setOpacity(k)
            icons.paint(p, "chevron-right", self.width() - 36 + 4 * k, 20, 18, theme.MUTED)


SUGGESTIONS = [
    ("Explore a topic", "Get a map of short cards instead of one long answer", "sprout", "", "map"),
    ("Read a document", "Summarise a PDF or ask it questions", "book-open", "", "file"),
    ("Write a Word document", "Say what it is about, get a finished .docx", "file-text", "Write a short document about ", "word"),
    ("Make a presentation", "Real slides with speaker notes", "presentation", "Make a presentation about ", "slides"),
    ("Fix or write code", "Paste an error, or describe the function you need", "code-xml",
     "Explain this error and how to fix it:\n\n", "chat"),
]


class WelcomePage(QWidget):
    prompt_chosen = Signal(str, str)
    testdrive_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(48, 0, 24, 0)
        row.setSpacing(10)
        row.addStretch(1)
        column = QWidget()
        column.setMaximumWidth(500)
        row.addWidget(column, 100)
        self.plant = Plant()
        self.plant.setMaximumWidth(560)
        row.addWidget(self.plant, 104)
        row.addStretch(1)
        lay = QVBoxLayout(column)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addStretch(3)
        title = QLabel("What do you want to\nget to the root of?")
        title.setObjectName("display")
        title.setContentsMargins(14, 0, 0, 0)
        lay.addWidget(title)
        lay.addSpacing(8)
        tag = QLabel("Everything stays on this computer unless you switch Web on.")
        tag.setObjectName("muted")
        tag.setStyleSheet("font-size: 15px;")
        tag.setWordWrap(True)
        tag.setContentsMargins(14, 0, 0, 0)
        lay.addWidget(tag)
        lay.addSpacing(20)
        for name, sub, icon, prompt, kind in SUGGESTIONS:
            r = StarterRow(name, sub, icon)
            r.clicked.connect(lambda _=False, t=prompt, k=kind: self.prompt_chosen.emit(t, k))
            lay.addWidget(r)
        lay.addSpacing(8)
        td = IconButton("flask-conical", "Eight graded tasks that show what each model can do",
                        "Test what this model can do", size=32)
        td.clicked.connect(self.testdrive_requested)
        lay.addWidget(td, 0, Qt.AlignLeft)
        lay.addSpacing(6)
        self.note = QLabel("")
        self.note.setObjectName("error")
        self.note.setContentsMargins(14, 0, 0, 0)
        self.note.setWordWrap(True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.note)
        lay.addStretch(3)

    def mouseMoveEvent(self, e):
        self.plant.look_at(e.position() - QPointF(self.plant.pos()))
        super().mouseMoveEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.plant.setVisible(self.width() >= 820)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.plant.play)

    def set_error(self, text: str):
        self.note.setText(text or "")


# ------------------------------------------------------------- chat view
class ChatView(QWidget):
    regenerate_requested = Signal()
    save_requested = Signal(str, str)

    def __init__(self, base_px: int = 15, parent=None):
        super().__init__(parent)
        self.base_px = base_px
        self.items: list[tuple[str, str, QWidget]] = []
        self.stream: AssistantMessage | None = None
        self.error_card: ErrorCard | None = None
        self._stick = True
        self._last: tuple = ([], None, "")
        self._error: str | None = None
        self._extras: dict[int, dict] = {}
        self._steps: list[dict] = []
        self.progress = Progress()              # of the answer being made; the window sets it

        self.stack = QStackedLayout(self)
        self.nothing = QLabel("Your next question starts a new stem.")
        self.nothing.setObjectName("muted")
        self.nothing.setAlignment(Qt.AlignCenter)
        self.stack.addWidget(self.nothing)

        self.scroll = motion.SmoothScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget()
        host.setObjectName("canvas")
        hl = QHBoxLayout(host)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addStretch(1)
        self.column = QWidget()
        self.column.setMaximumWidth(COLUMN_MAX)
        self.col_lay = QVBoxLayout(self.column)
        self.col_lay.setContentsMargins(30, 18, 30, 28)
        self.col_lay.setSpacing(28)
        self.col_lay.addStretch(1)
        hl.addWidget(self.column, 100)
        hl.addStretch(1)
        self.scroll.setWidget(host)
        self.stack.addWidget(self.scroll)

        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(self._on_range)
        bar.valueChanged.connect(self._on_value)

    # ---- scrolling ----------------------------------------------------
    def _on_range(self, _lo, hi):
        if self._stick:
            self.scroll.verticalScrollBar().setValue(hi)

    def _on_value(self, v):
        bar = self.scroll.verticalScrollBar()
        self._stick = v >= bar.maximum() - 48

    def scroll_to_bottom(self):
        self._stick = True
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))

    # ---- content ------------------------------------------------------
    def set_base_px(self, px: int):
        self.base_px = px
        self.rebuild()

    def rebuild(self):
        """Make every message again, for a new text size or theme (their HTML holds both)."""
        for _, _, w in self.items:
            self._remove(w)
        self.items.clear()
        if self.stream:
            self._remove(self.stream)
            self.stream = None
        msgs, streaming, model = self._last
        self.sync(msgs, streaming, model, self._error, False, self._extras, self._steps)

    def _remove(self, w: QWidget):
        self.col_lay.removeWidget(w)
        w.setParent(None)
        w.deleteLater()

    def _last_user_text(self, messages, upto: int) -> str:
        for role, content in reversed(messages[:upto]):
            if role == "user":
                return content
        return ""

    def _make_message(self, role: str, content: str, model: str, messages, idx: int) -> QWidget:
        if role == "user":
            return UserMessage(content, self.base_px, meta=self._extras.get(idx))
        w = self._make_answer(model, self._last_user_text(messages, idx))
        w.set_meta(self._extras.get(idx))
        w.set_text(content, False)
        return w

    def _make_answer(self, model: str, user_text: str) -> AssistantMessage:
        w = AssistantMessage(model, user_text, self.base_px)
        w.regenerate_requested.connect(self.regenerate_requested)
        w.save_requested.connect(self.save_requested)
        return w

    def sync(self, messages: list[tuple[str, str]], streaming: str | None, model: str,
             error: str | None = None, animate: bool = True, extras: dict[int, dict] | None = None,
             steps: list[dict] | None = None):
        """`extras` holds how a message was made, by its position. `steps` are those of the
        answer being written now."""
        self._last = (list(messages), streaming, model)
        self._extras = dict(extras or {})
        self._steps = steps or []
        self._error = error
        # how much of what is on screen still matches
        n_ok = 0
        while n_ok < len(self.items) and n_ok < len(messages) and self.items[n_ok][:2] == tuple(messages[n_ok]):
            n_ok += 1

        promote = (self.stream is not None and streaming is None and n_ok == len(self.items)
                   and len(messages) == n_ok + 1 and messages[-1][0] == "assistant")
        changed = n_ok < len(self.items) or len(messages) > n_ok

        if self.stream is not None and not promote and (streaming is None or changed):
            self._remove(self.stream)
            self.stream = None
        if self.stream is not None:
            self.col_lay.removeWidget(self.stream)
        if self.error_card is not None:
            self.col_lay.removeWidget(self.error_card)

        if promote:
            w = self.stream
            self.stream = None
            w.set_meta(self._extras.get(len(messages) - 1))
            w.set_text(messages[-1][1], False)
            self.items.append(("assistant", messages[-1][1], w))
            self.col_lay.insertWidget(len(self.items) - 1, w)
        else:
            while len(self.items) > n_ok:
                _, _, w = self.items.pop()
                self._remove(w)
            for idx in range(n_ok, len(messages)):
                role, content = messages[idx]
                w = self._make_message(role, content, model, messages, idx)
                self.items.append((role, content, w))
                self.col_lay.insertWidget(len(self.items) - 1, w)
                if animate and idx == len(messages) - 1 and len(messages) - n_ok <= 2:
                    motion.fade_in(w)

        if streaming is not None:
            if self.stream is None:
                self.stream = self._make_answer(model, self._last_user_text(messages, len(messages)))
                self.stream.work.begin(self.progress)
                if animate:
                    motion.fade_in(self.stream)
            self.col_lay.insertWidget(len(self.items), self.stream)
            self.stream.set_meta({"steps": self._steps}, live=True)
            self.stream.set_text(streaming, True)

        if self.error_card is not None and not error:
            self._remove(self.error_card)
            self.error_card = None
        if error:
            if self.error_card is None:
                self.error_card = ErrorCard(error)
            else:
                self.error_card.label.setText(error)
            pos = len(self.items) + (1 if self.stream else 0)
            self.col_lay.insertWidget(pos, self.error_card)

        # only the newest finished answer offers Regenerate
        last_assistant = None
        for idx, (role, _, w) in enumerate(self.items):
            if role == "assistant":
                last_assistant = idx
        for idx, (role, _, w) in enumerate(self.items):
            if role == "assistant":
                w.set_regen_visible(idx == last_assistant and idx == len(self.items) - 1)

        empty = not self.items and self.stream is None
        self.stack.setCurrentWidget(self.nothing if empty else self.scroll)

    def show_message(self, index: int, heading: str = ""):
        """Scroll to one message, or to a heading inside it."""
        if not 0 <= index < len(self.items):
            return
        self._stick = False

        def go():
            w = self.items[index][2] if index < len(self.items) else None
            if w is None:
                return
            y = w.mapTo(self.scroll.widget(), w.rect().topLeft()).y()
            if heading:
                for part in w.view.widgets:
                    found = part.document().find(heading) if isinstance(part, AutoBrowser) else None
                    if found and not found.isNull():
                        y = part.mapTo(self.scroll.widget(), part.cursorRect(found).topLeft()).y()
                        break
            self.scroll.verticalScrollBar().setValue(max(0, y - 18))
        QTimer.singleShot(0, go)

    def code_blocks(self) -> list[str]:
        out: list[str] = []
        for _, _, w in self.items:
            view = getattr(w, "view", None)
            if view:
                out += view.code_blocks()
        if self.stream:
            out += self.stream.view.code_blocks()
        return out
