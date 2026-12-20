"""Main window: sidebar (history + live monitor), chat page, performance page, settings panel."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPoint, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
    QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from . import APP_NAME, __version__, icons, motion, theme
from .chat_view import COLUMN_MAX, ChatView
from .context import Project, build_messages
from .controls import IconButton, Segmented, mix
from .db import Database
from .gauges import SpeedTrace, Vial
from .monitor import History, SystemMonitor
from .ollama_client import DEFAULT_HOST, ChatWorker, ModelListWorker, TitleWorker
from .palette import Command, CommandPalette
from .perf_page import PerformancePage, SidebarMonitor

DEFAULT_SYSTEM_PROMPT = (
    "You are an expert programming assistant helping a developer with their own projects. "
    "Be concise and practical. Give working code in fenced code blocks with the language "
    "named, explain only what is needed, and point out bugs or risks you notice. "
    "If you are not sure something exists (a function, a library, a file), say so instead of guessing."
)

SYSTEM_PRESETS = {
    "Coding assistant": DEFAULT_SYSTEM_PROMPT,
    "Code reviewer": (
        "You are a strict but friendly code reviewer. Review the code the user shares for "
        "bugs, security issues, readability and performance. List problems in order of "
        "importance and show a fixed version of the code."
    ),
    "Debugger": (
        "You are a debugging partner. Ask for missing details only if essential. Explain the "
        "most likely root cause of the error first, then give the smallest fix."
    ),
    "Git & GitHub helper": (
        "You are an expert in Git and GitHub. Give exact commands, explain what each does, "
        "and warn before anything that rewrites history or deletes data."
    ),
    "Python tutor": (
        "You are a patient Python tutor. Explain step by step with small examples and "
        "finish with one short exercise."
    ),
    "Technical writer": (
        "You write clear project documentation (README, design docs, specs). Use headings and "
        "short paragraphs. Ask one or two clarifying questions first if key details are missing."
    ),
}

MAX_ATTACH_BYTES = 200_000
LANG_BY_EXT = {
    ".py": "python", ".js": "javascript", ".ts": "typescript", ".tsx": "tsx", ".jsx": "jsx",
    ".java": "java", ".c": "c", ".h": "c", ".cpp": "cpp", ".cs": "csharp", ".go": "go",
    ".rs": "rust", ".kt": "kotlin", ".html": "html", ".css": "css", ".json": "json",
    ".md": "markdown", ".sh": "bash", ".sql": "sql", ".yml": "yaml", ".yaml": "yaml",
    ".xml": "xml", ".php": "php", ".rb": "ruby", ".swift": "swift", ".toml": "toml",
}


# ------------------------------------------------------------ workers
class PrepareWorker(QThread):
    """Rescans the project and builds the final message list off the UI thread."""

    ready = Signal(list, dict)
    failed = Signal(str)

    def __init__(self, project, system: str, history: list, num_ctx: int):
        super().__init__()
        self.project = project
        self.system = system
        self.history = history
        self.num_ctx = num_ctx

    def run(self):
        try:
            if self.project:
                self.project.refresh()
            msgs, info = build_messages(self.system, self.history, self.project, self.num_ctx)
            self.ready.emit(msgs, info)
        except Exception as exc:
            self.failed.emit(str(exc))


class IndexWorker(QThread):
    done = Signal(int)
    failed = Signal(str)

    def __init__(self, project):
        super().__init__()
        self.project = project

    def run(self):
        try:
            self.done.emit(self.project.refresh())
        except Exception as exc:
            self.failed.emit(str(exc))


# ------------------------------------------------------------- composer
class InputBox(QPlainTextEdit):
    """Grows with its text. Enter sends, Shift+Enter inserts a newline."""

    focus_changed = Signal(bool)

    def __init__(self, on_send):
        super().__init__()
        self.setObjectName("composerEdit")
        self._on_send = on_send
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setPlaceholderText("Ask about your code")
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        self._fit()

    def _fit(self, *_):
        lines = max(1.0, self.document().size().height())
        h = int(lines * self.fontMetrics().lineSpacing() + self.document().documentMargin() * 2 + 6)
        # no scrollbar until the box has stopped growing
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if h > 220 else Qt.ScrollBarAlwaysOff)
        self.setFixedHeight(max(34, min(h, 220)))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
            self._on_send()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, e):
        self.focus_changed.emit(True)
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self.focus_changed.emit(False)
        super().focusOutEvent(e)


class Composer(QFrame):
    """The message box. Its border eases to the accent colour when you start typing."""

    def __init__(self):
        super().__init__()
        self.focus = motion.Glide(self, 0.0, motion.FAST)

    def mousePressEvent(self, e):
        self.findChild(InputBox).setFocus()      # clicking anywhere in the box starts typing

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = self.focus.value
        p.setPen(QPen(mix(theme.BORDER, theme.ACCENT, k), 1 + 0.5 * k))
        p.setBrush(QColor(theme.BG if theme.NAME == "light" else theme.SURFACE2))
        p.drawRoundedRect(self.rect().toRectF().adjusted(1, 1, -1, -1), theme.R_XL, theme.R_XL)


def _centered(widget: QWidget, max_width: int = COLUMN_MAX) -> QWidget:
    """Put a widget in a column that lines up with the chat column."""
    host = QWidget()
    lay = QHBoxLayout(host)
    lay.setContentsMargins(30, 0, 30, 0)
    widget.setMaximumWidth(max_width)
    lay.addStretch(1)
    lay.addWidget(widget, 100)
    lay.addStretch(1)
    return host


class MainWindow(QMainWindow):
    reply_done = Signal(str, float, str)   # answer text, tokens/second, model name

    def __init__(self, db: Database | None = None):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}")
        self.resize(1360, 860)
        self.setMinimumSize(900, 600)

        self.db = db or Database()
        self.qs = QSettings("plevel", "plevel")
        self.host = DEFAULT_HOST

        self.chat_id: int | None = None
        self.messages: list[tuple[str, str]] = []
        self.attachments: list[Path] = []
        self.worker: ChatWorker | None = None
        self.model_worker: ModelListWorker | None = None
        self.title_worker: TitleWorker | None = None
        self.streaming_text: str | None = None
        self.token_count = 0
        self.t_start = 0.0
        self.ollama_error: str | None = None
        self.installed_models: list[str] = []
        self.project: Project | None = None
        self.index_worker: IndexWorker | None = None
        self.prepare_worker: PrepareWorker | None = None
        self.monitor: SystemMonitor | None = None
        self.testdrive = None
        self.pending_model = ""
        self.last_info: dict | None = None
        self._cancel_prepare = False
        self.last_stats: dict | None = None
        self.history = History()
        self.speed: list[tuple[float, float]] = []      # (time, tokens per second) of one reply
        self._token_times: list[float] = []
        self._switching_theme = False

        self._speed_timer = QTimer(self)
        self._speed_timer.setInterval(400)
        self._speed_timer.timeout.connect(self._measure_speed)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(70)
        self._render_timer.timeout.connect(self._render)

        self._build_ui()
        self._build_menu()
        self._restore_settings()
        self.reload_chat_list()
        self.refresh_models()
        last = self.qs.value("last_project", "")
        if last and Path(last).is_dir():
            self.set_project(last, persist=False)
        self._update_title()
        self._render()
        self.input.setFocus()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("canvas")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())
        h.addWidget(self._build_center(), 1)
        self.setCentralWidget(root)
        self._build_drawer(root)
        self.palette_ = CommandPalette(root)
        self.statusBar().hide()

    def _build_sidebar(self) -> QWidget:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(268)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(12, 16, 12, 12)
        lay.setSpacing(10)

        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 0)
        brand.setSpacing(11)
        self.mark = Vial(18)
        brand.addWidget(self.mark)
        name = QLabel(APP_NAME)
        name.setObjectName("brand")
        brand.addWidget(name)
        brand.addStretch(1)
        self.menu_btn = IconButton("ellipsis", "Menu", on="SURFACE")
        self.menu_btn.clicked.connect(self._open_menu)
        brand.addWidget(self.menu_btn)
        lay.addLayout(brand)
        lay.addSpacing(4)

        new_btn = QPushButton(" New chat")
        new_btn.setObjectName("primary")
        new_btn.setIcon(icons.icon("plus", theme.ON_ACCENT))
        new_btn.setCursor(Qt.PointingHandCursor)
        new_btn.setFocusPolicy(Qt.TabFocus)
        new_btn.setToolTip("Start a new chat (Ctrl+N)")
        new_btn.clicked.connect(self.new_chat)
        lay.addWidget(new_btn)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search chats")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.textChanged.connect(self.reload_chat_list)
        lay.addWidget(self.search_box)

        self.chat_list = QListWidget()
        self.chat_list.itemClicked.connect(self._on_chat_clicked)
        self.chat_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.chat_list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.chat_list.setTextElideMode(Qt.ElideRight)
        self.chat_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.chat_list.customContextMenuRequested.connect(self._chat_context_menu)
        lay.addWidget(self.chat_list, 1)

        self.side_monitor = SidebarMonitor()
        self.side_monitor.clicked.connect(lambda: self.show_performance(True))
        lay.addWidget(self.side_monitor)
        self.meters = self.side_monitor.meters
        self.sys_model_label = self.side_monitor.model_label
        self.sys_label = QLabel("", side)   # compact one-liner, kept for tests
        self.sys_label.setVisible(False)
        return side

    def _build_center(self) -> QWidget:
        center = QWidget()
        center.setObjectName("canvas")
        self.center = center
        lay = QVBoxLayout(center)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ---- header ---------------------------------------------------
        head = QWidget()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(22, 12, 16, 10)
        hl.setSpacing(4)
        self.back_btn = IconButton("arrow-left", "Back to the chat (Esc)")
        self.back_btn.clicked.connect(lambda: self.show_performance(False))
        self.back_btn.hide()
        hl.addWidget(self.back_btn)
        self.title_label = QLabel("New chat")
        self.title_label.setObjectName("title")
        self.title_label.setContentsMargins(6, 0, 0, 0)
        hl.addWidget(self.title_label, 1)
        find = IconButton("search", "Find a chat, model or action (Ctrl+K)")
        find.clicked.connect(self.open_palette)
        hl.addWidget(find)
        self.perf_btn = IconButton("activity", "Performance (Ctrl+P)")
        self.perf_btn.setCheckable(True)
        self.perf_btn.clicked.connect(self.show_performance)
        hl.addWidget(self.perf_btn)
        self.settings_btn = IconButton("sliders-horizontal", "Settings (Ctrl+,)")
        self.settings_btn.setCheckable(True)
        self.settings_btn.clicked.connect(self._toggle_settings)
        hl.addWidget(self.settings_btn)
        lay.addWidget(head)

        self.pages = QStackedWidget()
        self.chat_page = self._build_chat_page()
        self.perf = PerformancePage()
        self.pages.addWidget(self.chat_page)
        self.pages.addWidget(self.perf)
        lay.addWidget(self.pages, 1)
        return center

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.chat = ChatView(15)
        self.chat.prompt_chosen.connect(self._use_prompt)
        self.chat.regenerate_requested.connect(self.regenerate)
        self.chat.testdrive_requested.connect(self.open_testdrive)
        lay.addWidget(self.chat, 1)

        # ---- composer -------------------------------------------------
        foot = QWidget()
        fl = QVBoxLayout(foot)
        fl.setContentsMargins(0, 4, 0, 12)
        fl.setSpacing(6)

        self.attach_label = QLabel("")
        self.attach_label.setObjectName("muted")
        self.attach_label.setVisible(False)
        fl.addWidget(_centered(self.attach_label))
        self.context_label = QLabel("")
        self.context_label.setObjectName("muted")
        self.context_label.setWordWrap(True)
        self.context_label.setVisible(False)
        fl.addWidget(_centered(self.context_label))

        self.composer = Composer()
        cl = QVBoxLayout(self.composer)
        cl.setContentsMargins(10, 13, 10, 10)
        cl.setSpacing(8)
        self.input = InputBox(self.send_or_stop)
        self.input.focus_changed.connect(lambda on: self.composer.focus.to(1.0 if on else 0.0))
        # the text starts where the icons below it start (icons sit 10 px inside their buttons)
        text_row = QHBoxLayout()
        text_row.setContentsMargins(9, 0, 8, 0)
        text_row.addWidget(self.input)
        cl.addLayout(text_row)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        on = "BG" if theme.NAME == "light" else "SURFACE2"
        self.attach_btn = IconButton("paperclip", "Attach code files (Ctrl+O)", on=on)
        self.attach_btn.clicked.connect(self.attach_files)
        row.addWidget(self.attach_btn)
        self.project_btn = IconButton("folder", "", "Project: none", on=on)
        self.project_btn.menu_mark = True
        self.project_btn.setToolTip("Give the model your code: it reads the folder and picks "
                                    "the files relevant to each question")
        self.project_btn.clicked.connect(self._open_project_menu)
        row.addWidget(self.project_btn)
        row.addStretch(1)
        self.model_combo = QComboBox()
        self.model_combo.setObjectName("model")
        self.model_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.model_combo.setMaximumWidth(300)
        self.model_combo.setToolTip("Which local model answers")
        self.model_combo.currentTextChanged.connect(self._on_model_changed)
        row.addWidget(self.model_combo)
        self.send_btn = IconButton("arrow-up", "Send (Enter)", kind="solid", size=38)
        self.send_btn.clicked.connect(self.send_or_stop)
        row.addWidget(self.send_btn)
        cl.addLayout(row)
        fl.addWidget(_centered(self.composer))

        status = QHBoxLayout()
        status.setSpacing(10)
        status.addStretch(1)
        self.status_label = QLabel("")
        self.status_label.setObjectName("tiny")
        status.addWidget(self.status_label)
        self.speed_trace = SpeedTrace()
        self.speed_trace.hide()
        status.addWidget(self.speed_trace)
        status.addStretch(1)
        fl.addLayout(status)
        lay.addWidget(foot)
        return page

    DRAWER = 330

    def _build_drawer(self, root: QWidget):
        """Settings slide over the page instead of squeezing it, so no text has to re-wrap."""
        self.settings_panel = QFrame(root)
        self.settings_panel.setObjectName("drawer")
        self.settings_panel.setFixedWidth(self.DRAWER)
        self.drawer_open = motion.Glide(self.settings_panel, 0.0, motion.NORMAL, changed=self._place_drawer)
        lay = QVBoxLayout(self.settings_panel)
        lay.setContentsMargins(20, 14, 16, 18)
        lay.setSpacing(8)

        def section(text: str):
            label = QLabel(text)
            label.setObjectName("section")
            lay.addWidget(label)

        head = QHBoxLayout()
        h = QLabel("Settings")
        h.setObjectName("brand")
        head.addWidget(h)
        head.addStretch(1)
        close = IconButton("x", "Close settings")
        close.clicked.connect(lambda: self._toggle_settings(False))
        head.addWidget(close)
        lay.addLayout(head)
        lay.addSpacing(6)

        section("Theme")
        self.theme_switch = Segmented([("light", "Light", "sun"), ("dark", "Dark", "moon"),
                                       ("system", "System", "monitor")])
        self.theme_switch.chosen.connect(self.set_theme)
        lay.addWidget(self.theme_switch)
        lay.addSpacing(12)

        section("Instructions for the model")
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Choose a preset")
        self.preset_combo.addItems(SYSTEM_PRESETS.keys())
        self.preset_combo.currentIndexChanged.connect(self._on_preset)
        lay.addWidget(self.preset_combo)
        self.system_edit = QPlainTextEdit()
        self.system_edit.setObjectName("sysedit")
        self.system_edit.setPlaceholderText("What the model should always do in this chat")
        self.system_edit.setMinimumHeight(140)
        self.system_edit.textChanged.connect(self._on_system_changed)
        lay.addWidget(self.system_edit, 1)
        lay.addSpacing(12)

        def slider(title: str, lo: int, hi: int, changed, note: str):
            row = QHBoxLayout()
            name = QLabel(title)
            name.setObjectName("section")
            value = QLabel()
            value.setObjectName("muted")
            row.addWidget(name)
            row.addStretch(1)
            row.addWidget(value)
            lay.addLayout(row)
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setFixedHeight(24)
            s.valueChanged.connect(changed)
            lay.addWidget(s)
            hint = QLabel(note)
            hint.setObjectName("tiny")
            hint.setWordWrap(True)
            lay.addWidget(hint)
            lay.addSpacing(12)
            return s, value

        self.temp_slider, self.temp_label = slider(
            "Temperature", 0, 20, self._on_temp, "0.2 for code and facts, 0.8 for ideas")
        self.ctx_slider, self.ctx_label = slider(
            "Context length", 2, 32, self._on_ctx,
            "Longer sees more of your code, but uses more memory and starts answering later")
        host = QLabel(f"Ollama at {self.host}")
        host.setObjectName("tiny")
        lay.addWidget(host)
        self.settings_panel.hide()

    def _place_drawer(self):
        root = self.centralWidget()
        if root is None:
            return
        k = self.drawer_open.value
        self.settings_panel.setFixedHeight(root.height())
        self.settings_panel.move(round(root.width() - self.DRAWER * k), 0)
        self.settings_panel.setVisible(k > 0.001)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_drawer()

    def _build_menu(self):
        """One menu behind the "more" button. Actions also live on the window, which is
        what keeps their shortcuts working without a menu bar."""
        def act(text, slot, shortcut=None, checkable=False, icon="chevron-right"):
            a = QAction(text, self)
            a.setCheckable(checkable)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            (a.toggled if checkable else a.triggered).connect(slot)
            a.setData(icon)
            self.addAction(a)
            return a

        plain = lambda f: lambda *_: f()        # drop Qt's "checked" argument
        self.auto_title_action = act("Name new chats with the model", lambda *_: None, checkable=True)
        self.auto_title_action.setToolTip("Uses one extra short model call per new chat")
        self.monitor_action = act("Live system monitor", self._set_monitor, checkable=True)
        self.calm_action = act("Reduce motion", motion.set_reduced, checkable=True)
        self.regen_action = act("Try the last question again", plain(self.regenerate), "Ctrl+Shift+R",
                                icon="rotate-ccw")
        self.menu_groups = [
            [act("New chat", plain(self.new_chat), QKeySequence.New, icon="plus"),
             act("Open project folder", plain(self.open_project_dialog), "Ctrl+Shift+O", icon="folder"),
             act("Attach files", plain(self.attach_files), "Ctrl+O", icon="paperclip"),
             act("Export chat as Markdown", plain(self.export_chat), "Ctrl+E", icon="download")],
            [act("Find anything", plain(self.open_palette), "Ctrl+K", icon="search"),
             act("Performance", plain(self._toggle_performance), "Ctrl+P", icon="activity"),
             act("Settings", plain(lambda: self._toggle_settings(not self.drawer_open.target)), "Ctrl+,",
                 icon="sliders-horizontal"),
             act("Refresh models", plain(self.refresh_models), "Ctrl+R", icon="refresh-cw"),
             self.regen_action,
             act("Test what a model can do", plain(self.open_testdrive), "Ctrl+T", icon="flask-conical")],
            [act("Bigger text", plain(lambda: self._zoom(1)), "Ctrl+=", icon="plus"),
             act("Smaller text", plain(lambda: self._zoom(-1)), "Ctrl+-"),
             self.monitor_action, self.auto_title_action, self.calm_action],
            [act("About Plevel", plain(self._about)),
             act("Quit", plain(self.close), QKeySequence.Quit, icon="x")],
        ]
        act("Focus input", plain(self.input.setFocus), "Ctrl+L")
        act("Stop or go back", plain(self._escape), "Esc")

    def _open_menu(self):
        menu = QMenu(self)
        for i, group in enumerate(self.menu_groups):
            if i:
                menu.addSeparator()
            menu.addActions(group)
        menu.popup(self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft()))

    def _open_project_menu(self):
        menu = QMenu(self)
        menu.addAction("Open project folder", self.open_project_dialog)
        if self.project:
            menu.addAction("Scan again", self.rescan_project)
            menu.addAction("Close project", self.close_project)
        top = self.project_btn.mapToGlobal(self.project_btn.rect().topLeft())
        menu.popup(top - QPoint(0, menu.sizeHint().height() + 6))

    # ------------------------------------------------- pages, theme, palette
    def show_performance(self, on: bool):
        page = self.perf if on else self.chat_page
        self.perf_btn.setChecked(bool(on))
        if self.pages.currentWidget() is page:
            return

        def change():
            self.pages.setCurrentWidget(page)
            self.back_btn.setVisible(bool(on))
            self._update_title()
        motion.crossfade(self.center, change)
        if self.monitor:
            self.monitor.set_detailed(bool(on))
        if not on:
            self.input.setFocus()
            return
        if self.speed:
            self.perf.show_speed(self.speed, self.pending_model)
        if self.last_stats:
            self.perf.show_stats(self.last_stats, self.history)
        elif not self.monitor:
            self.perf.show_off()

    def _toggle_performance(self):
        self.show_performance(self.pages.currentWidget() is not self.perf)

    def set_theme(self, mode: str):
        """Switch light / dark / system with one dissolve over the whole window."""
        if self._switching_theme:
            return
        self._switching_theme = True
        bar = self.chat.scroll.verticalScrollBar()
        at = bar.value()

        def change():
            theme.install(QApplication.instance(), mode)
            for b in (self.attach_btn, self.project_btn):
                b.on = "BG" if theme.NAME == "light" else "SURFACE2"
            self.chat.rebuild()
            if self.testdrive:
                self.testdrive.recolour()
        try:
            motion.crossfade(self.centralWidget(), change, 320)
        finally:
            self._switching_theme = False
        QTimer.singleShot(0, lambda: bar.setValue(at))
        self.theme_switch.set_value(mode)
        self.qs.setValue("theme", mode)

    def _system_theme_changed(self, *_):
        if theme.MODE == "system" and not self._switching_theme:
            if theme.NAME != ("dark" if theme.system_is_dark() else "light"):
                self.set_theme("system")

    def open_palette(self):
        if self.palette_.isVisible():
            self.palette_.dismiss()
            return
        cmds = []
        for group in self.menu_groups:
            for a in group:
                if a.isCheckable():
                    state = "On" if a.isChecked() else "Off"
                    cmds.append(Command(a.text(), a.toggle, "check", state, "option toggle"))
                else:
                    cmds.append(Command(a.text(), a.trigger, a.data(), a.shortcut().toString(),
                                        "cpu gpu ram memory monitor speed" if a.text() == "Performance" else ""))
        for mode, icon in (("light", "sun"), ("dark", "moon"), ("system", "monitor")):
            cmds.append(Command(f"Use {mode} theme", lambda m=mode: self.set_theme(m), icon, "Theme", "colour color mode"))
        for name in self.installed_models:
            cmds.append(Command(name, lambda n=name: self.model_combo.setCurrentText(n), "cpu", "Model", "model switch"))
        for row in self.db.list_chats(""):
            cmds.append(Command(row["title"], lambda i=row["id"]: self._busy() or self.open_chat(i),
                                "chevron-right", "Chat"))
        self.palette_.open(cmds)

    # ----------------------------------------------------------- settings
    def _restore_settings(self):
        geo = self.qs.value("geometry")
        if geo:
            self.restoreGeometry(geo)
        self.temp_slider.setValue(int(float(self.qs.value("temperature", 0.2)) * 10))
        self.ctx_slider.setValue(int(int(self.qs.value("num_ctx", 8192)) / 1024))
        self._on_temp(self.temp_slider.value())
        self._on_ctx(self.ctx_slider.value())
        self.default_system = self.qs.value("system_prompt", DEFAULT_SYSTEM_PROMPT)
        self.system_edit.setPlainText(self.default_system)
        self.auto_title_action.setChecked(self.qs.value("auto_title", "false") == "true")
        self.monitor_action.setChecked(self.qs.value("monitor", "true") == "true")
        self.calm_action.setChecked(self.qs.value("reduce_motion", "false") == "true")
        self.chat.base_px = int(self.qs.value("text_px", 15))
        self.theme_switch.set_value(theme.MODE)
        QApplication.instance().styleHints().colorSchemeChanged.connect(self._system_theme_changed)

    def closeEvent(self, event):
        self.qs.setValue("geometry", self.saveGeometry())
        self.qs.setValue("temperature", self.temperature())
        self.qs.setValue("num_ctx", self.num_ctx())
        self.qs.setValue("system_prompt", self.system_edit.toPlainText())
        self.qs.setValue("auto_title", "true" if self.auto_title_action.isChecked() else "false")
        self.qs.setValue("text_px", self.chat.base_px)
        self.qs.setValue("reduce_motion", "true" if self.calm_action.isChecked() else "false")
        self.qs.setValue("last_model", self.model_combo.currentText())
        self.qs.setValue("monitor", "true" if self.monitor_action.isChecked() else "false")
        self.qs.setValue("last_project", str(self.project.root) if self.project else "")
        if self.testdrive:
            self.testdrive.close()
        if self.monitor:
            self.monitor.stop()
            self.monitor.wait(3000)
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)
        for w in (self.prepare_worker, self.index_worker):
            if w and w.isRunning():
                w.wait(3000)
        self.db.close()
        super().closeEvent(event)

    def temperature(self) -> float:
        return self.temp_slider.value() / 10

    def num_ctx(self) -> int:
        return self.ctx_slider.value() * 1024

    def _on_temp(self, v: int):
        self.temp_label.setText(f"{v / 10:.1f}")

    def _on_ctx(self, v: int):
        self.ctx_label.setText(f"{v * 1024:,} tokens")

    def _on_preset(self, idx: int):
        if idx <= 0:
            return
        self.system_edit.setPlainText(SYSTEM_PRESETS[self.preset_combo.currentText()])
        self.preset_combo.setCurrentIndex(0)

    def _on_system_changed(self):
        if self.chat_id is not None:
            self.db.update_chat(self.chat_id, system_prompt=self.system_edit.toPlainText())

    def _toggle_settings(self, show: bool):
        self.settings_panel.raise_()
        self.drawer_open.to(1.0 if show else 0.0)
        self.settings_btn.setChecked(bool(show))

    def _zoom(self, delta: int):
        self.chat.set_base_px(max(11, min(22, self.chat.base_px + delta)))

    def _escape(self):
        if self.drawer_open.target:
            self._toggle_settings(False)
        elif self.pages.currentWidget() is self.perf:
            self.show_performance(False)
        elif self._busy():
            self.send_or_stop()

    def _use_prompt(self, text: str):
        self.input.setPlainText(text)
        self.input.setFocus()
        cur = self.input.textCursor()
        cur.movePosition(cur.MoveOperation.End)
        self.input.setTextCursor(cur)

    def _about(self):
        QMessageBox.about(
            self, f"About {APP_NAME}",
            f"<b>{APP_NAME} {__version__}</b><br>A private chat app for your local Ollama models, "
            f"built for coding help.<br>Everything stays on this computer.",
        )

    def open_testdrive(self):
        from .testdrive import TestDriveDialog
        if self.testdrive is None:
            self.testdrive = TestDriveDialog(self)
        self.testdrive.show()
        self.testdrive.raise_()
        self.testdrive.activateWindow()

    def run_prompt(self, text: str) -> bool:
        """Start a fresh chat with `text` (used by the test drive). False if busy."""
        if self._busy():
            return False
        self.new_chat()
        self.input.setPlainText(text)
        self.send()
        return True

    # ------------------------------------------------------------- models
    def refresh_models(self):
        self.status_label.setText("Connecting to Ollama")
        self.model_worker = ModelListWorker(self.host)
        self.model_worker.done.connect(self._on_models)
        self.model_worker.failed.connect(self._on_models_failed)
        self.model_worker.start()

    def _on_models(self, names: list[str]):
        self.ollama_error = None
        self.installed_models = names
        current = self.model_combo.currentText() or self.qs.value("last_model", "")
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(names)
        if current in names:
            self.model_combo.setCurrentText(current)
        elif names:
            # prefer the small model for quick answers on a 4 GB GPU
            small = [n for n in names if "1.5b" in n or ":1b" in n or ":3b" in n]
            self.model_combo.setCurrentText((small or names)[0])
        self.model_combo.blockSignals(False)
        self.status_label.setText(f"Connected to Ollama, {len(names)} model{'s' if len(names) != 1 else ''} installed")
        if not names:
            self.ollama_error = "Ollama is running but has no models. Run:  ollama pull qwen2.5-coder:7b"
        self._render()

    def _on_models_failed(self, err: str):
        self.ollama_error = (
            f"Can't reach Ollama at {self.host}.\n"
            "Start it with:  sudo systemctl start ollama   and then press Ctrl+R\n\n"
            f"Details: {err}"
        )
        self.status_label.setText("Ollama not reachable")
        self._render()

    def _on_model_changed(self, name: str):
        if self.chat_id is not None and name:
            self.db.update_chat(self.chat_id, model=name)

    # -------------------------------------------------------------- chats
    def chat_rows(self) -> int:
        """Number of real chats in the list (section headers not counted)."""
        return sum(1 for i in range(self.chat_list.count())
                   if self.chat_list.item(i).data(Qt.UserRole) is not None)

    @staticmethod
    def _group_name(ts: float) -> str:
        d = datetime.fromtimestamp(ts).date()
        today = date.today()
        if d >= today:
            return "Today"
        if d == today - timedelta(days=1):
            return "Yesterday"
        if d > today - timedelta(days=7):
            return "Last 7 days"
        return "Older"

    def reload_chat_list(self):
        self.chat_list.clear()
        searching = bool(self.search_box.text().strip())
        group = None
        for row in self.db.list_chats(self.search_box.text()):
            if not searching:
                g = self._group_name(row["updated"])
                if g != group:
                    group = g
                    header = QListWidgetItem(g)
                    header.setFlags(Qt.NoItemFlags)
                    self.chat_list.addItem(header)
            item = QListWidgetItem(row["title"])
            item.setData(Qt.UserRole, row["id"])
            item.setToolTip(row["title"])
            self.chat_list.addItem(item)
            if row["id"] == self.chat_id:
                self.chat_list.setCurrentItem(item)

    def _update_title(self):
        if self.pages.currentWidget() is self.perf:
            self.title_label.setText("Performance")
            return
        title = "New chat"
        if self.chat_id is not None:
            chat = self.db.get_chat(self.chat_id)
            if chat:
                title = chat["title"]
        self.title_label.setText(title)

    def new_chat(self):
        if self._busy():
            return
        self.show_performance(False)
        self.chat_id = None
        self.messages = []
        self.attachments = []
        self.last_info = None
        self._update_attach_label()
        self._update_context_label()
        self.chat_list.clearSelection()
        self.system_edit.blockSignals(True)
        self.system_edit.setPlainText(self.default_system)
        self.system_edit.blockSignals(False)
        self._update_title()
        self._render()
        self.input.setFocus()

    def _on_chat_clicked(self, item: QListWidgetItem):
        cid = item.data(Qt.UserRole)
        if cid is None or self._busy():
            return
        self.open_chat(cid)

    def open_chat(self, chat_id: int):
        chat = self.db.get_chat(chat_id)
        if not chat:
            return
        self.show_performance(False)
        self.chat_id = chat_id
        self.messages = [(m["role"], m["content"]) for m in self.db.get_messages(chat_id)]
        self.system_edit.blockSignals(True)
        self.system_edit.setPlainText(chat["system_prompt"])
        self.system_edit.blockSignals(False)
        if chat["model"] in self.installed_models:
            self.model_combo.blockSignals(True)
            self.model_combo.setCurrentText(chat["model"])
            self.model_combo.blockSignals(False)
        self.last_info = None
        proj = chat["project"]
        if proj and Path(proj).is_dir():
            if not self.project or str(self.project.root) != str(Path(proj).resolve()):
                self.set_project(proj, persist=False)
        elif self.project:
            self._drop_project()
        self._update_context_label()
        self._update_title()
        self._render(scroll_bottom=True)

    def _chat_context_menu(self, pos):
        item = self.chat_list.itemAt(pos)
        if not item or item.data(Qt.UserRole) is None:
            return
        menu = QMenu(self)
        rename = menu.addAction("Rename")
        delete = menu.addAction("Delete")
        chosen = menu.exec(self.chat_list.mapToGlobal(pos))
        cid = item.data(Qt.UserRole)
        if chosen == rename:
            text, ok = QInputDialog.getText(self, "Rename chat", "Title:", text=item.text())
            if ok and text.strip():
                self.db.update_chat(cid, title=text.strip()[:80])
                self.reload_chat_list()
                self._update_title()
        elif chosen == delete:
            if QMessageBox.question(self, "Delete chat", f"Delete “{item.text()}”?") == QMessageBox.Yes:
                if self._busy() and cid == self.chat_id:
                    return
                self.db.delete_chat(cid)
                if cid == self.chat_id:
                    self.new_chat()
                self.reload_chat_list()

    def export_chat(self):
        if not self.messages:
            QMessageBox.information(self, "Export", "This chat is empty.")
            return
        chat = self.db.get_chat(self.chat_id) if self.chat_id else None
        name = (chat["title"] if chat else "chat").replace("/", "-")
        path, _ = QFileDialog.getSaveFileName(self, "Export chat", f"{name}.md", "Markdown (*.md)")
        if not path:
            return
        lines = [f"# {name}", ""]
        for role, content in self.messages:
            lines += [f"## {'You' if role == 'user' else 'Assistant'}", "", content, ""]
        Path(path).write_text("\n".join(lines), encoding="utf-8")
        self.status_label.setText(f"Exported to {path}")

    # --------------------------------------------------------- attachments
    def attach_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Attach code files")
        for p in paths:
            path = Path(p)
            if path.stat().st_size > MAX_ATTACH_BYTES:
                QMessageBox.warning(self, "File too large",
                                    f"{path.name} is over {MAX_ATTACH_BYTES // 1000} KB. "
                                    "Attach a smaller file or paste the relevant part.")
                continue
            if path not in self.attachments:
                self.attachments.append(path)
        self._update_attach_label()

    def _update_attach_label(self):
        if self.attachments:
            self.attach_label.setText("Attached: " + ", ".join(p.name for p in self.attachments)
                                      + ". Sent with your next message.")
            self.attach_label.setVisible(True)
        else:
            self.attach_label.setVisible(False)

    def _read_attachments(self) -> str:
        blocks = []
        for path in self.attachments:
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                blocks.append(f"(Could not read {path.name}: {exc})")
                continue
            lang = LANG_BY_EXT.get(path.suffix.lower(), "")
            blocks.append(f"File `{path.name}`:\n```{lang}\n{text.rstrip()}\n```")
        return "\n\n".join(blocks)

    # ------------------------------------------------------------ sending
    def _busy(self) -> bool:
        if (self.worker and self.worker.isRunning()) or \
                (self.prepare_worker and self.prepare_worker.isRunning()):
            self.status_label.setText("Wait for the reply to finish, or press Stop (Esc).")
            return True
        return False

    def send_or_stop(self):
        if self.prepare_worker and self.prepare_worker.isRunning():
            self._cancel_prepare = True
            self.send_btn.setEnabled(False)
            self.status_label.setText("Stopping")
            return
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.send_btn.setEnabled(False)
            self.status_label.setText("Stopping")
            return
        self.send()

    def send(self):
        text = self.input.toPlainText().strip()
        files = self._read_attachments()
        if not text and not files:
            return
        model = self.model_combo.currentText()
        if not model:
            QMessageBox.warning(self, "No model", self.ollama_error or "No model selected yet.")
            return
        content = (text + "\n\n" + files).strip() if files else text

        if self.chat_id is None:
            first = (text or self.attachments[0].name).splitlines()[0]
            title = first[:40]
            if len(first) > 40 and " " in title:
                title = title.rsplit(" ", 1)[0] + "…"      # never cut a word in half
            self.chat_id = self.db.create_chat(
                model=model, system_prompt=self.system_edit.toPlainText(), title=title,
                project=str(self.project.root) if self.project else "")
            self.reload_chat_list()
            self._update_title()
        self.db.add_message(self.chat_id, "user", content)
        self.messages.append(("user", content))
        self.input.clear()
        self.attachments = []
        self._update_attach_label()
        self._start_generation(model)

    def regenerate(self):
        if self._busy() or not self.messages:
            return
        if self.messages[-1][0] == "assistant":
            self.messages.pop()
            self.db.delete_last_message(self.chat_id)
        if not self.messages or self.messages[-1][0] != "user":
            return
        self._start_generation(self.model_combo.currentText())

    def _start_generation(self, model: str):
        self.streaming_text = ""
        self.ollama_error = None
        self.token_count = 0
        self.t_start = time.time()
        self._cancel_prepare = False
        self.pending_model = model
        self._set_generating(True)
        self.status_label.setText("Reading your project" if self.project else "")
        self.prepare_worker = PrepareWorker(
            self.project, self.system_edit.toPlainText(), list(self.messages), self.num_ctx())
        self.prepare_worker.ready.connect(self._on_prepared)
        self.prepare_worker.failed.connect(self._on_prepare_failed)
        self.prepare_worker.start()
        self._render(scroll_bottom=True)

    def _on_prepared(self, msgs: list, info: dict):
        if self._cancel_prepare:
            self.streaming_text = None
            self._set_generating(False)
            self.status_label.setText("Stopped")
            self._render()
            return
        self.last_info = info
        self._update_context_label()
        options = {"temperature": self.temperature(), "num_ctx": self.num_ctx()}
        self.worker = ChatWorker(self.pending_model, msgs, options, self.host)
        self.worker.token.connect(self._on_token)
        self.worker.finished_ok.connect(self._on_finished)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()
        self.status_label.setText("")

    def _on_prepare_failed(self, err: str):
        self.streaming_text = None
        self._set_generating(False)
        self.ollama_error = f"Could not prepare the request: {err}"
        self.status_label.setText("Error while reading project")
        self._render()

    def _set_generating(self, on: bool):
        self.send_btn.set_icon("square" if on else "arrow-up", "Stop (Esc)" if on else "Send (Enter)")
        self.send_btn.setEnabled(True)
        self.regen_action.setEnabled(not on)
        self.model_combo.setEnabled(not on)
        self.speed_trace.setVisible(False)
        if on:
            self.speed, self._token_times = [], []
        else:
            self._speed_timer.stop()

    def _on_token(self, piece: str):
        self.streaming_text = (self.streaming_text or "") + piece
        self.token_count += 1
        self._token_times.append(time.time())
        if not self._speed_timer.isActive():
            self._speed_timer.start()
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _measure_speed(self):
        """Tokens per second over the last moment, for the live readout and the graph."""
        now = time.time()
        first = self._token_times[0] if self._token_times else now
        self._token_times = [t for t in self._token_times if t > now - 1.5]
        if not self.speed:
            self._speed_start = first
        span = min(1.5, now - self._speed_start)
        if span < 0.3:
            return
        tps = len(self._token_times) / span
        self.speed.append((now, tps))
        self.speed_trace.set([v for _, v in self.speed])
        self.speed_trace.setVisible(len(self.speed) > 1)
        self.status_label.setText(f"Writing, {tps:.0f} tokens per second")
        if self.pages.currentWidget() is self.perf:
            self.perf.show_speed(self.speed, self.pending_model)

    def _on_finished(self, full: str):
        elapsed = max(time.time() - self.t_start, 0.001)
        tps = self.token_count / elapsed
        self.streaming_text = None
        if full.strip():
            self.messages.append(("assistant", full))
            if self.chat_id is not None:
                self.db.add_message(self.chat_id, "assistant", full)
        self._set_generating(False)
        self.status_label.setText(
            f"{self.token_count} tokens in {elapsed:.1f} s, {tps:.1f} per second")
        self._render()
        self.reload_chat_list()
        self.reply_done.emit(full, tps, self.pending_model)
        if (self.auto_title_action.isChecked() and len(self.messages) == 2
                and self.chat_id is not None):
            self.title_worker = TitleWorker(self.model_combo.currentText(), self.messages[0][1], self.host)
            cid = self.chat_id
            self.title_worker.title.connect(lambda t, cid=cid: self._set_title(cid, t))
            self.title_worker.start()

    def _set_title(self, chat_id: int, title: str):
        self.db.update_chat(chat_id, title=title)
        self.reload_chat_list()
        if chat_id == self.chat_id:
            self._update_title()

    def _on_failed(self, err: str):
        # If some text arrived, finished_ok follows and finishes the UI reset.
        self.ollama_error = f"Request failed: {err}"
        if not self.streaming_text:
            self.streaming_text = None
            self._set_generating(False)
            self._render()
            self.reply_done.emit("", 0.0, self.pending_model)
        self.status_label.setText("Error: " + err.splitlines()[0][:120])

    # ------------------------------------------------------------ project
    def open_project_dialog(self):
        if self._busy():
            return
        start = str(self.project.root.parent) if self.project else str(Path.home())
        path = QFileDialog.getExistingDirectory(self, "Choose project folder", start)
        if path:
            self.set_project(path)

    def set_project(self, path: str, persist: bool = True):
        p = Path(path)
        if not p.is_dir():
            self.status_label.setText(f"Folder not found: {path}")
            return
        self.project = Project(p)
        self.last_info = None
        self.project_btn.setText(f"Project: {self.project.name}")
        self.project_btn.setToolTip(str(self.project.root))
        if persist and self.chat_id is not None:
            self.db.update_chat(self.chat_id, project=str(self.project.root))
        self._start_index()

    def _start_index(self):
        if not self.project:
            return
        proj = self.project
        self.context_label.setText(f"Scanning {proj.name}")
        self.context_label.setVisible(True)
        self.index_worker = IndexWorker(proj)
        self.index_worker.done.connect(lambda n, proj=proj: self._on_indexed(proj, n))
        self.index_worker.failed.connect(lambda e: self.status_label.setText("Project scan failed: " + e))
        self.index_worker.start()

    def _on_indexed(self, proj: Project, n: int):
        if proj is self.project:
            self._update_context_label()
            self.status_label.setText(f"Project {proj.name}: {n} files indexed")

    def rescan_project(self):
        if self.project and not self._busy():
            self._start_index()

    def close_project(self):
        if self._busy():
            return
        if self.chat_id is not None:
            self.db.update_chat(self.chat_id, project="")
        self._drop_project()

    def _drop_project(self):
        self.project = None
        self.last_info = None
        self.project_btn.setText("Project: none")
        self.project_btn.setToolTip("Give the model your code")
        self._update_context_label()

    def _update_context_label(self):
        proj = self.project
        if not proj:
            self.context_label.setVisible(False)
            return
        if proj.file_count == 0:
            self.context_label.setText(
                f"Project {proj.name}: no readable code files found in this folder.")
            self.context_label.setToolTip("")
            self.context_label.setVisible(True)
            return
        text = f"Project {proj.name}: {proj.file_count} files (~{proj.total_tokens / 1000:.0f}k tokens)"
        notes = []
        if proj.skipped_large:
            notes.append(f"{proj.skipped_large} large files skipped")
        if proj.truncated:
            notes.append("folder too big, only part indexed")
        info = self.last_info
        tip = ""
        if info:
            nf = len(info["files"])
            text += (f". The last question used {info['chunks']} snippet{'s' if info['chunks'] != 1 else ''} "
                     f"from {nf} file{'s' if nf != 1 else ''} "
                     f"(~{info['project_tokens'] / 1000:.1f}k of {info['num_ctx'] // 1024}k tokens)")
            if info["history_dropped"]:
                notes.append(f"{info['history_dropped']} older messages left out to fit")
            tip = "Files used:\n" + "\n".join(info["files"]) if info["files"] else ""
        if notes:
            text += ". " + ", ".join(notes).capitalize()
        self.context_label.setText(text)
        self.context_label.setToolTip(tip)
        self.context_label.setVisible(True)

    # ------------------------------------------------------------ monitor
    def _set_monitor(self, on: bool):
        if on and not self.monitor:
            self.monitor = SystemMonitor(self.host, 2.0)
            self.monitor.set_detailed(self.pages.currentWidget() is self.perf)
            self.monitor.stats.connect(self._on_stats)
            self.monitor.start()
        elif not on and self.monitor:
            self.monitor.stop()
            self.monitor.wait(3000)
            self.monitor = None
            self.last_stats = None
            self.sys_label.setText("")
            self.side_monitor.switch_off()
            self.perf.show_off()

    def _on_stats(self, st: dict):
        if self.monitor is None:
            return                      # a reading that was on its way when it was turned off
        self.last_stats = st
        self.history.add(st)
        self.side_monitor.show_stats(st)
        if self.pages.currentWidget() is self.perf:
            self.perf.show_stats(st, self.history)
        g = st["gpu"]
        parts = [self.meters["ram"].text(), self.meters["cpu"].text()]
        if g:
            parts += [self.meters["gpu"].text(), self.meters["vram"].text()]
        self.sys_label.setText(", ".join(parts))

    # ----------------------------------------------------------- rendering
    def _render(self, scroll_bottom: bool = False):
        err = self.ollama_error if self.streaming_text is None else None
        self.chat.sync(self.messages, self.streaming_text,
                       self.model_combo.currentText() or "assistant", error=err)
        if scroll_bottom:
            self.chat.scroll_to_bottom()
