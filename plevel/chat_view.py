"""Chat widgets: auto-height prose, code cards, message bubbles, welcome page.

Every message is made of real widgets (not one big HTML page), so long lines
wrap, code blocks get their own Copy/Save buttons, and a streaming reply only
re-renders the piece that is changing.
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFontMetricsF, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QSizePolicy,
    QStackedLayout, QTextBrowser, QTextEdit, QVBoxLayout, QWidget,
)

from . import icons, motion, theme
from .controls import IconButton, mix
from .gauges import Vial
from .render import highlight_html, md_to_html, split_segments, suggest_filename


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
        path, _ = QFileDialog.getSaveFileName(self, "Save file", str(Path.home() / name))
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

    def update_text(self, text: str, caret: bool = False):
        segs = split_segments(text)
        for i, seg in enumerate(segs):
            last = i == len(segs) - 1
            car = caret and last
            key = (seg.kind, seg.body, seg.lang, car)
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

    @staticmethod
    def _apply(w: QWidget, seg, caret: bool):
        if seg.kind == "code":
            w.set_code(seg.body, seg.lang)
        elif seg.kind == "doc":
            w.set_doc(seg.body, caret)
        else:
            w.setHtml(md_to_html(seg.body, caret_html() if caret else ""))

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
    def __init__(self, text: str, base_px: int = 15, parent=None):
        super().__init__(parent)
        self.raw = text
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
            w = min(max_w, math.ceil(longest) + 32 + 6)
        self.bubble.setFixedWidth(max(w, 60))


class Waiting(QWidget):
    """Shown until the first word arrives: the level, with its bubble looking for centre."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        self.vial = Vial(20)
        self.label = QLabel("Thinking")
        self.label.setObjectName("muted")
        lay.addWidget(self.vial)
        lay.addWidget(self.label)
        lay.addStretch(1)

    def setVisible(self, on: bool):
        if on:
            self.vial.busy()
        else:
            self.vial.settle()
        super().setVisible(on)


class AssistantMessage(QWidget):
    regenerate_requested = Signal()

    def __init__(self, model: str, user_text: str = "", base_px: int = 15, parent=None):
        super().__init__(parent)
        self.raw = ""
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        self.waiting = Waiting()
        col.addWidget(self.waiting)
        self.view = SegmentView(user_text=user_text, base_px=base_px)
        col.addWidget(self.view)

        self.actions = QWidget()
        al = QHBoxLayout(self.actions)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(18)
        self.copy_btn = CopyButton("Copy", lambda: self.raw, "Copy the whole answer", flush=True)
        self.regen_btn = IconButton("rotate-ccw", "Ask again with the same question", "Try again", size=30, flush=True)
        self.regen_btn.clicked.connect(self.regenerate_requested)
        self.name = QLabel(model)
        self.name.setObjectName("tiny")
        al.addWidget(self.copy_btn)
        al.addWidget(self.regen_btn)
        al.addStretch(1)
        al.addWidget(self.name)
        col.addWidget(self.actions)
        self.actions.setVisible(False)
        self.waiting.setVisible(False)

    def set_text(self, text: str, streaming: bool):
        self.raw = text
        self.view.update_text(text, caret=streaming)
        wait = streaming and not text.strip()
        if wait != self.waiting.isVisibleTo(self):
            self.waiting.setVisible(wait)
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
    """One way to begin: a coloured icon, what it does, and a line that lights up on hover."""

    def __init__(self, title: str, subtitle: str, icon: str, colour: str, parent=None):
        super().__init__(parent)
        self.title, self.subtitle, self.icon_name, self.colour = title, subtitle, icon, colour
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedHeight(64)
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
        p.setPen(QPen(QColor(theme.ACCENT), 1.5) if self.hasFocus() else Qt.NoPen)
        p.setBrush(mix(theme.BG, theme.SURFACE, 1.0 if self.isDown() else k))
        p.drawRoundedRect(r, theme.R_LG, theme.R_LG)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.stat(self.colour)))
        p.drawRoundedRect(QRectF(12, 12, 40, 40), 10, 10)
        icons.paint(p, self.icon_name, 22, 22, 20, theme.ON_STAT[self.colour.upper()])
        p.setPen(QColor(theme.TEXT))
        p.setFont(theme.font(15, 600))
        p.drawText(QRectF(68, 11, self.width() - 110, 22), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setPen(QColor(theme.MUTED))
        p.setFont(theme.font(13))
        p.drawText(QRectF(68, 32, self.width() - 110, 20), Qt.AlignLeft | Qt.AlignVCenter, self.subtitle)
        if k > 0:
            p.setOpacity(k)
            icons.paint(p, "chevron-right", self.width() - 38 + 4 * k, 23, 18, theme.MUTED)


SUGGESTIONS = [
    ("Explain an error", "Paste a traceback and get the cause and the fix", "bug", "cpu",
     "Explain this error and how to fix it:\n\n"),
    ("Review my code", "Bugs, risks and cleaner alternatives", "scan-search", "gpu",
     "Review this code for bugs and improvements:\n\n```\n\n```"),
    ("Write a function", "Describe it in a sentence, get working code", "code-xml", "ram",
     "Write a Python function that "),
    ("Fix my git mess", "Exact commands, with a warning before anything risky", "git-branch", "vram",
     "I made a mistake in git. Give me the exact commands to "),
]


class WelcomePage(QWidget):
    prompt_chosen = Signal(str)
    testdrive_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(30, 0, 30, 0)
        row.addStretch(1)
        column = QWidget()
        column.setMaximumWidth(560)
        row.addWidget(column, 100)
        row.addStretch(1)
        lay = QVBoxLayout(column)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addStretch(2)
        self.vial = Vial(38)
        # everything lines up with the icons, which sit 12 px inside their rows
        mark = QHBoxLayout()
        mark.setContentsMargins(12, 0, 0, 0)
        mark.addWidget(self.vial)
        mark.addStretch(1)
        lay.addLayout(mark)
        lay.addSpacing(22)
        title = QLabel("What are we working on?")
        title.setObjectName("display")
        title.setContentsMargins(12, 0, 0, 0)
        lay.addWidget(title)
        lay.addSpacing(6)
        tag = QLabel("Everything you type stays on this laptop, even offline.")
        tag.setObjectName("muted")
        tag.setStyleSheet("font-size: 15px;")
        tag.setContentsMargins(12, 0, 0, 0)
        lay.addWidget(tag)
        lay.addSpacing(24)
        for name, sub, icon, colour, prompt in SUGGESTIONS:
            r = StarterRow(name, sub, icon, colour)
            r.clicked.connect(lambda _=False, t=prompt: self.prompt_chosen.emit(t))
            lay.addWidget(r)
        lay.addSpacing(12)
        td = IconButton("flask-conical", "Eight graded tasks that show what each model can do",
                        "Test what this model can do", size=32)
        td.clicked.connect(self.testdrive_requested)
        lay.addWidget(td)
        lay.addSpacing(10)
        self.note = QLabel("")
        self.note.setObjectName("error")
        self.note.setContentsMargins(12, 0, 0, 0)
        self.note.setWordWrap(True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.note)
        lay.addStretch(3)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.vial.tip)

    def set_error(self, text: str):
        self.note.setText(text or "")


# ------------------------------------------------------------- chat view
class ChatView(QWidget):
    prompt_chosen = Signal(str)
    regenerate_requested = Signal()
    testdrive_requested = Signal()

    def __init__(self, base_px: int = 15, parent=None):
        super().__init__(parent)
        self.base_px = base_px
        self.items: list[tuple[str, str, QWidget]] = []
        self.stream: AssistantMessage | None = None
        self.error_card: ErrorCard | None = None
        self._stick = True
        self._last: tuple = ([], None, "")
        self._error: str | None = None

        self.stack = QStackedLayout(self)
        self.welcome = WelcomePage()
        self.welcome.prompt_chosen.connect(self.prompt_chosen)
        self.welcome.testdrive_requested.connect(self.testdrive_requested)
        self.stack.addWidget(self.welcome)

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
        self.sync(msgs, streaming, model, self._error, animate=False)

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
            return UserMessage(content, self.base_px)
        w = AssistantMessage(model, self._last_user_text(messages, idx), self.base_px)
        w.regenerate_requested.connect(self.regenerate_requested)
        w.set_text(content, False)
        return w

    def sync(self, messages: list[tuple[str, str]], streaming: str | None, model: str,
             error: str | None = None, animate: bool = True):
        self._last = (list(messages), streaming, model)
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
                self.stream = AssistantMessage(model, self._last_user_text(messages, len(messages)), self.base_px)
                self.stream.regenerate_requested.connect(self.regenerate_requested)
                if animate:
                    motion.fade_in(self.stream)
            self.col_lay.insertWidget(len(self.items), self.stream)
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

        self.welcome.set_error(error or "")
        empty = not self.items and self.stream is None
        self.stack.setCurrentWidget(self.welcome if empty else self.scroll)

    def code_blocks(self) -> list[str]:
        out: list[str] = []
        for _, _, w in self.items:
            view = getattr(w, "view", None)
            if view:
                out += view.code_blocks()
        if self.stream:
            out += self.stream.view.code_blocks()
        return out
