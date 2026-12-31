"""Main window: sidebar (history + live monitor), chat page, performance page, settings panel."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
    QSlider, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from . import APP_NAME, __version__, icons, motion, theme
from .arrangement import Arrangement
from .chat_view import COLUMN_MAX, ChatView, WelcomePage
from .chat_list import ChatList
from .context import Project, build_messages
from .controls import ElidedLabel, IconButton, Segmented, mix
from .db import Database
from .documents import DOCUMENTS, FILTER, OLD_OFFICE, Document, DocumentError, read_document
from .export import FORMATS, file_name, save as save_as, title_of
from .gauges import SpeedTrace
from .job_view import DocBar, seconds
from .map_view import MapView
from .mark import Mark
from .jobs import GENERAL_PROMPT, LENGTH, Job, instructions
from .monitor import History, SystemMonitor
from .ollama_client import (
    DEFAULT_HOST, ChatWorker, JobWorker, ModelInfo, ModelListWorker, TitleWorker,
)
from .palette import Command, CommandPalette
from .perf_page import PerformancePage, SidebarMonitor
from .progress import Pace, Progress
from .studio import ModelsPage, TeamDialog, default_team
from .system import START_OLLAMA, documents_dir, home, settings
from .task import Task, Thread, wait_for_all
from .tree import Node, section_text, split_sections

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

REPORT_URL = "https://github.com/pankqx/plevel/issues/new?title=Harmful%20answer"
MAX_ATTACH_BYTES = 200_000
LANG_BY_EXT = {
    ".py": "python", ".js": "javascript", ".ts": "typescript", ".tsx": "tsx", ".jsx": "jsx",
    ".java": "java", ".c": "c", ".h": "c", ".cpp": "cpp", ".cs": "csharp", ".go": "go",
    ".rs": "rust", ".kt": "kotlin", ".html": "html", ".css": "css", ".json": "json",
    ".md": "markdown", ".sh": "bash", ".sql": "sql", ".yml": "yaml", ".yaml": "yaml",
    ".xml": "xml", ".php": "php", ".rb": "ruby", ".swift": "swift", ".toml": "toml",
}


# what the three choices beside the message box are called: (key, icon, name, explanation)
MAKES = [("chat", "message-square", "Answer", "Answer on one card"),
         ("map", "sprout", "Explore", "Explore a topic: a map of short cards"),
         ("word", "file-text", "Word", "Write a Word document (.docx)"),
         ("slides", "presentation", "Slides", "Make a presentation (.pptx)")]
MODES = [("solo", "message-square", "One model", "One model answers. Fastest."),
         ("compare", "scale", "Compare", "Every model answers, the lead picks the best and fixes it"),
         ("team", "users", "Team", "The lead splits the work, each model does a part, the lead combines it")]
ABOUT = {"deeper": "Go deeper into this: what matters most that has not been said yet?",
         "simpler": "Explain this again in plain words, for somebody who is new to it.",
         "example": "Give one concrete, worked example of this."}
QUICK = {"summary": "Summarise this document.",
         "points": "List the key points of this document, with the page each one comes from."}


# ------------------------------------------------------------ workers
class PrepareWorker(Thread):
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


class ReadWorker(Thread):
    """Reads attached documents one after another."""

    read = Signal(object)               # Document
    problem = Signal(str)
    progress = Signal(str)

    def __init__(self, paths: list[Path]):
        super().__init__()
        self.paths = paths
        self.stopped = False

    def run(self):
        while self.paths and not self.stopped:      # more may be added while this runs
            path = self.paths.pop(0)
            self.progress.emit(f"Reading {path.name}")
            try:
                doc = read_document(path, lambda i, n, name=path.name: self.progress.emit(
                    f"Reading {name}, page {i} of {n}"), lambda: self.stopped)
            except DocumentError as exc:
                if not self.stopped:
                    self.problem.emit(str(exc))
                continue
            self.read.emit(doc)


class IndexWorker(Thread):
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
        self.setPlaceholderText("Ask anything, or drop a file here")
        self.setAcceptDrops(False)              # the window takes dropped files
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

    def event(self, e):
        # with nothing left to take back in the text, Ctrl+Z belongs to the map
        if e.type() == QEvent.ShortcutOverride and (
                (e.matches(QKeySequence.Undo) and not self.document().isUndoAvailable()) or
                (e.matches(QKeySequence.Redo) and not self.document().isRedoAvailable())):
            e.ignore()
            return False
        return super().event(e)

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


def first_title(text: str) -> str:
    """A name for a chat, made from its first question."""
    first = (text.strip().splitlines() or [""])[0]
    title = first[:40]
    if len(first) > 40 and " " in title:
        title = title.rsplit(" ", 1)[0] + "…"      # never cut a word in half
    return title


class MainWindow(QMainWindow):
    reply_done = Signal(str, float, str)   # answer text, tokens/second, model name

    def __init__(self, db: Database | None = None):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}")
        self.resize(1360, 860)
        self.setMinimumSize(900, 600)

        self.db = db or Database()
        self.qs = settings()
        self.host = DEFAULT_HOST

        self.chat_id: int | None = None
        self.messages: list[tuple[str, str]] = []
        self.extras: dict[int, dict] = {}       # how a message was made, by its position
        self.rows: list[dict] = []              # the whole chat, with every branch; `messages` is one path through it
        self.at = 0                             # the last message of that path; 0 starts a new stem
        self.section = ""                       # the heading somebody asked about, if they picked one card of an answer
        self.note = ""                          # or the note on the map they picked
        self.view = "map"
        self.pace = Pace(Path(self.db.path).with_name("pace.json"))
        self.progress = Progress(self.pace)
        self.attachments: list[Path] = []       # small text files, pasted into the next message
        self.docs: list[Document] = []          # documents that stay with this chat
        self.read_worker: ReadWorker | None = None
        self.reading = ""                       # "Reading report.pdf, page 3 of 40"
        self.waiting_to_send = False
        self.live_steps: list[dict] = []        # steps of the answer being made now
        self.job_meta: dict | None = None
        self.make, self.mode = "chat", "solo"
        self.team: list[str] = []
        self.lead = ""
        self.models: dict[str, ModelInfo] = {}
        self.save_task: Task | None = None
        self.worker: ChatWorker | JobWorker | None = None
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
        self.making = "chat"                    # what the answer being written will be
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

        self.setAcceptDrops(True)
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
        self.sidebar = side
        side.setFixedWidth(268)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(12, 16, 12, 12)
        lay.setSpacing(10)

        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 0)
        brand.setSpacing(11)
        self.mark = Mark(34)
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

        self.chat_list = ChatList()
        self.chat_list.open_requested.connect(self._on_chat_clicked)
        self.chat_list.rename_requested.connect(self.rename_chat)
        self.chat_list.delete_requested.connect(self.delete_chat)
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
        self.side_btn = IconButton("panel-left", "Hide or show the list of chats (Ctrl+B)")
        self.side_btn.clicked.connect(self._toggle_sidebar)
        hl.addWidget(self.side_btn)
        self.back_btn = IconButton("arrow-left", "Back to the chat (Esc)")
        self.back_btn.clicked.connect(lambda: self.show_page(self.chat_page))
        self.back_btn.hide()
        hl.addWidget(self.back_btn)
        self.title_label = ElidedLabel("New chat")
        self.title_label.setObjectName("title")
        self.title_label.setContentsMargins(6, 0, 0, 0)
        hl.addWidget(self.title_label)
        self.rename_btn = IconButton("pencil", "Rename this chat (F2)", size=32)
        self.rename_btn.clicked.connect(lambda: self.rename_chat())
        hl.addWidget(self.rename_btn)
        self.delete_btn = IconButton("trash-2", "Delete this chat", size=32)
        self.delete_btn.clicked.connect(lambda: self.delete_chat())
        hl.addWidget(self.delete_btn)
        hl.addStretch(1)
        self.view_switch = Segmented([("map", "Map", "network"), ("both", "Both", "columns-2"), ("thread", "Read", "text")])
        self.view_switch.setFixedWidth(246)
        self.view_switch.setToolTip("Map: every card at once. Read: one path, from top to bottom. (Ctrl+1, 2, 3)")
        self.view_switch.chosen.connect(self.set_view)
        hl.addWidget(self.view_switch)
        hl.addSpacing(10)
        find = IconButton("search", "Find a chat, model or action (Ctrl+K)")
        find.clicked.connect(self.open_palette)
        hl.addWidget(find)
        self.models_btn = IconButton("box", "Models: make, edit, download (Ctrl+M)")
        self.models_btn.setCheckable(True)
        self.models_btn.clicked.connect(lambda on: self.show_page(self.studio if on else self.chat_page))
        hl.addWidget(self.models_btn)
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
        self.studio = ModelsPage(self.host)
        self.studio.changed.connect(self.refresh_models)
        self.studio.use_model.connect(self._chat_with)
        self.pages.addWidget(self.chat_page)
        self.pages.addWidget(self.perf)
        self.pages.addWidget(self.studio)
        lay.addWidget(self.pages, 1)
        return center

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.body = QStackedWidget()
        self.welcome = WelcomePage()
        self.welcome.prompt_chosen.connect(self._use_prompt)
        self.welcome.testdrive_requested.connect(self.open_testdrive)
        self.body.addWidget(self.welcome)
        self.chat = ChatView(15)
        self.chat.regenerate_requested.connect(self.regenerate)
        self.chat.save_requested.connect(self.save_answer)
        self.map = MapView()
        self.map.picked.connect(self._on_pick)
        self.map.opened.connect(self._on_open_card)
        self.map.copy_requested.connect(self._copy_card)
        self.map.save_requested.connect(lambda n, kind: self.save_answer(kind, self._card_text(n)))
        self.map.delete_requested.connect(self.delete_card)
        self.map.arranged.connect(self._on_arranged)
        self.map.restyled.connect(self._remember_style)
        self.map.named.connect(self._name_map)
        self.map.said.connect(lambda text: self.status_label.setText(text))
        self.map.missing.connect(lambda name: self.status_label.setText(f"{name} was moved or deleted. Save as makes it again."))
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(1)
        self.split.addWidget(self.map)
        self.split.addWidget(self.chat)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.body.addWidget(self.split)
        lay.addWidget(self.body, 1)

        # ---- composer -------------------------------------------------
        foot = QWidget()
        fl = QVBoxLayout(foot)
        fl.setContentsMargins(0, 4, 0, 12)
        fl.setSpacing(6)

        self.doc_bar = DocBar()
        self.doc_bar.remove_document.connect(self.remove_document)
        self.doc_bar.remove_file.connect(self.remove_file)
        self.doc_bar.action.connect(self._doc_action)
        self.error_bar = QLabel("")
        self.error_bar.setObjectName("errorbar")
        self.error_bar.setWordWrap(True)
        self.error_bar.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.error_bar.hide()
        fl.addWidget(_centered(self.error_bar))
        self.from_bar = QWidget()
        fb = QHBoxLayout(self.from_bar)
        fb.setContentsMargins(12, 0, 0, 0)
        fb.setSpacing(4)
        self.from_label = ElidedLabel("")
        self.from_label.setObjectName("muted")
        fb.addWidget(self.from_label, 1)
        self.about_btns = []
        for key, icon, text, tip in (("deeper", "shovel", "Go deeper", "One click: ask for what matters most that was not said yet"),
                                     ("simpler", "feather", "Simpler", "One click: explain it again in plain words"),
                                     ("example", "lightbulb", "Example", "One click: show a worked example")):
            b = IconButton(icon, tip, text, size=28)
            b.clicked.connect(lambda _=False, k=key: self.ask_about(k))
            fb.addWidget(b)
            self.about_btns.append(b)
        self.fresh_btn = IconButton("plus", "Ask something unrelated on the same map", "New stem", size=28)
        self.fresh_btn.clicked.connect(lambda: self.map.pick(""))
        fb.addWidget(self.fresh_btn)
        self.from_bar.hide()
        fl.addWidget(_centered(self.from_bar))
        fl.addWidget(_centered(self.doc_bar))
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
        self.attach_btn = IconButton("paperclip", "Attach a PDF, Word, PowerPoint, picture or code file (Ctrl+O)", on=on)
        self.attach_btn.clicked.connect(self.attach_files)
        row.addWidget(self.attach_btn)
        self.project_btn = IconButton("folder", "", "Project: none", on=on)
        self.project_btn.menu_mark = True
        self.project_btn.setToolTip("Give the model your code: it reads the folder and picks "
                                    "the files relevant to each question")
        self.project_btn.clicked.connect(self._open_project_menu)
        row.addWidget(self.project_btn)
        self.web_btn = IconButton("globe", "Search the web for this chat's questions. Your search words leave the "
                                  "laptop; your files don't. (Ctrl+Shift+W)", "Web", on=on)
        self.web_btn.setCheckable(True)
        self.web_btn.toggled.connect(self._on_web)
        row.addWidget(self.web_btn)
        self.make_btn = IconButton("message-square", "What to make: an answer, a Word document or slides", "Answer", on=on)
        self.make_btn.menu_mark = True
        self.make_btn.clicked.connect(self._open_make_menu)
        row.addWidget(self.make_btn)
        row.addStretch(1)
        self.mode_btn = IconButton("users", "Use one model, or let several work together", "One model", on=on)
        self.mode_btn.menu_mark = True
        self.mode_btn.clicked.connect(self._open_mode_menu)
        row.addWidget(self.mode_btn)
        self.model_combo = QComboBox()
        self.model_combo.setObjectName("model")
        self.model_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.model_combo.setMaximumWidth(230)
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
        outer = QVBoxLayout(self.settings_panel)
        outer.setContentsMargins(1, 0, 0, 0)
        scroll = motion.SmoothScrollArea()          # a small window scrolls instead of squashing
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        lay = QVBoxLayout(inner)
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

        section("Answers")
        self.length_switch = Segmented([("short", "Short", ""), ("normal", "Normal", ""), ("full", "Detailed", "")])
        self.length_switch.chosen.connect(lambda v: self.qs.setValue("length", v))
        lay.addWidget(self.length_switch)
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
        self.own_note = QLabel("")
        self.own_note.setObjectName("tiny")
        self.own_note.setWordWrap(True)
        self.own_note.hide()
        lay.addWidget(self.own_note)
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
        self._fit_composer()
        QTimer.singleShot(0, self._fit_composer)        # again when the new widths are known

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
             act("Search the web for my questions", plain(self.web_btn.toggle), "Ctrl+Shift+W", icon="globe"),
             act("Export chat as Markdown", plain(self.export_chat), "Ctrl+E", icon="download"),
             act("Export the map as a picture", plain(self.export_map), "Ctrl+Shift+E", icon="map"),
             act("Rename this chat", plain(self.rename_chat), "F2", icon="pencil"),
             act("Delete this chat", plain(self.delete_chat), icon="trash-2")],
            [act("Find anything", plain(self.open_palette), "Ctrl+K", icon="search"),
             act("Map", plain(lambda: self.set_view("map")), "Ctrl+1", icon="network"),
             act("Map and reading side by side", plain(lambda: self.set_view("both")), "Ctrl+2", icon="columns-2"),
             act("Read one path from top to bottom", plain(lambda: self.set_view("thread")), "Ctrl+3", icon="text"),
             act("See the whole map", plain(self.map.fit), "Ctrl+0", icon="scan"),
             act("Write a note on the map", plain(self._new_note), "Ctrl+Shift+N", icon="sticky-note"),
             act("Name this map", plain(self._ask_map_name), icon="pencil"),
             act("Undo the last change to the map", plain(self.map.undo), QKeySequence.Undo, icon="undo-2"),
             act("Redo it", plain(self.map.redo), "Ctrl+Shift+Z", icon="undo-2"),
             act("Hide or show the list of chats", plain(self._toggle_sidebar), "Ctrl+B", icon="panel-left"),
             act("Models", plain(self._toggle_models), "Ctrl+M", icon="box"),
             act("Choose who works together", plain(self.choose_team), icon="users"),
             act("Performance", plain(self._toggle_performance), "Ctrl+P", icon="activity"),
             act("Settings", plain(lambda: self._toggle_settings(not self.drawer_open.target)), "Ctrl+,",
                 icon="sliders-horizontal"),
             act("Refresh models", plain(self.refresh_models), "Ctrl+R", icon="refresh-cw"),
             self.regen_action,
             act("Test what a model can do", plain(self.open_testdrive), "Ctrl+T", icon="flask-conical")],
            [act("Bigger text", plain(lambda: self._zoom(1)), "Ctrl+=", icon="plus"),
             act("Smaller text", plain(lambda: self._zoom(-1)), "Ctrl+-"),
             self.monitor_action, self.auto_title_action, self.calm_action],
            [act("Report a harmful answer", plain(self.report_answer), icon="bug"),
             act("About Plevel", plain(self._about)),
             act("Quit", plain(self.close), QKeySequence.Quit, icon="x")],
        ]
        act("Focus input", plain(self.input.setFocus), "Ctrl+L")
        for key, d in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, -1)), ("Down", (0, 1))):
            act(f"Card {key.lower()}", plain(lambda d=d: self.map._walk(*d)), f"Alt+{key}")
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
    def show_page(self, page: QWidget):
        """Switch between the chat, the performance page and the models page."""
        self.perf_btn.setChecked(page is self.perf)
        self.models_btn.setChecked(page is self.studio)
        if self.pages.currentWidget() is page:
            return

        def change():
            self.pages.setCurrentWidget(page)
            self.back_btn.setVisible(page is not self.chat_page)
            self.side_btn.setVisible(page is self.chat_page)
            self._show_view_switch()
            self._update_title()
        motion.crossfade(self.center, change)
        if self.monitor:
            self.monitor.set_detailed(page is self.perf)
        if page is self.chat_page:
            self.input.setFocus()
        elif page is self.perf:
            if self.speed:
                self.perf.show_speed(self.speed, self.pending_model)
            if self.last_stats:
                self.perf.show_stats(self.last_stats, self.history)
            elif not self.monitor:
                self.perf.show_off()

    # ------------------------------------------------------ map and reading
    def _show_view_switch(self):
        self.view_switch.setVisible(self.pages.currentWidget() is self.chat_page and self.body.currentWidget() is self.split)

    def set_view(self, view: str):
        """"map", "thread", or "both" side by side."""
        self.view = view if view in ("map", "both", "thread") else "map"
        self.view_switch.set_value(self.view)
        self.map.setVisible(self.view != "thread")
        self.chat.setVisible(self.view != "map")
        if self.view == "both":
            w = max(self.split.width(), 600)
            self.split.setSizes([round(w * 0.54), round(w * 0.46)])
        self.qs.setValue("view", self.view)
        self.show_page(self.chat_page)
        self.map._auto = True
        self._render()

    def _toggle_sidebar(self):
        hide = self.sidebar.isVisible()
        motion.crossfade(self.centralWidget(), lambda: self.sidebar.setVisible(not hide))
        self.qs.setValue("sidebar", "false" if hide else "true")

    def _row(self, mid: int) -> dict | None:
        return next((m for m in self.rows if m["id"] == mid), None)

    def _follow(self, mid: int, section: str = "", note: str = ""):
        """Make the path that ends at message `mid` the current one. 0: a new stem, or the note `note`."""
        path, row = [], self._row(mid)
        while row:
            path.append(row)
            row = self._row(row["parent"])
        path.reverse()
        self.at, self.section = (path[-1]["id"] if path else 0), section if path else ""
        self.note = "" if path else note
        self.messages = [(m["role"], m["content"]) for m in path]
        self.extras = {i: m["meta"] for i, m in enumerate(path) if m["meta"]}

    def _card_key(self) -> str:
        """The card on the map that stands for where we are."""
        row = self._row(self.at)
        if not row:
            return self.note
        key = f"q{row['parent'] if row['role'] == 'assistant' else row['id']}"
        if self.section:
            asked = (self._row(row["parent"]) or {}).get("meta", {})
            heads = [t for t, _ in split_sections(row["content"], always=asked.get("make") == "map")[1]]
            if self.section in heads:
                return f"{key}#{heads.index(self.section)}"
        return key

    def _history(self) -> list[tuple[str, str]]:
        """The path as the model gets it. Where a question was about one card of an answer, only that
        card is sent: a small model does better with less to look at. Notes and connected cards come
        along in front of the question that needs them, as something said before, so that they are
        never mistaken for the question itself (which is what a web search is made from)."""
        out: list[tuple[str, str]] = []
        for i, (role, text) in enumerate(self.messages):
            meta = self.extras.get(i, {})
            if role == "user":
                before = out.pop()[1] if out and out[-1][0] == "assistant" else ""
                if meta.get("section") and before:
                    before = section_text(before, meta["section"])
                more = [before] if before else []
                if meta.get("about"):
                    more.append(f"The note on the map that the next question is about:\n{meta['about']}")
                more += [f"Another card on the map, connected with this one: “{c['title']}”\n{c['text']}" for c in meta.get("also", [])]
                if more:
                    out.append(("assistant", "\n\n".join(more)))
            out.append((role, text))
        return out

    def _connected(self) -> list[dict]:
        """The cards somebody connected with the one the next question grows from, short enough to fit beside it."""
        found = []
        for key in self.map.state.linked(self._card_key()):
            node = self.map.nodes.get(key)
            if node and (text := self._card_text(node).strip()):
                found.append({"title": node.title or "a note", "text": text})
        room = self.num_ctx() * 0.2 * 3.5 / max(1, len(found))         # letters for each
        return [{**c, "text": c["text"] if len(c["text"]) <= room else c["text"][:int(room)].rsplit(" ", 1)[0] + " …"} for c in found]

    def _on_pick(self, node: Node | None):
        if self.streaming_text is not None:             # an answer is being written: stay where it grows
            self.map.selected = self._card_key()
            self.map._mark_path()
            return
        note = node.key if node and node.meta.get("note") else ""
        self._follow((node.answer_id or node.ask_id) if node else 0, node.section if node else "", note)
        self._show_from()
        self._save_layout()
        if self.view != "map":
            self._render()
            if node and not note:
                self._scroll_to_card(node)
        self.input.setFocus()

    def _on_open_card(self, node: Node):
        if node.meta.get("note"):
            self.map.edit_note(node.key)
            return
        if self.view == "map":
            self.set_view("both")
        if self.streaming_text is None:
            self._scroll_to_card(node)

    def _scroll_to_card(self, node: Node):
        i = len(self.messages) - 1
        self.chat.show_message(i if node.section else max(0, i - 1), node.section)

    def _show_from(self):
        """Above the message box: what the next question will grow from."""
        busy = self.streaming_text is not None
        show = bool(self.rows or self.map.state.notes) and not busy
        if show:
            row = self._row(self.at)
            key = self._card_key()
            if not key:
                text = "Starts a new stem on this map"
            else:
                text = f"From {'your note ' if self.note else ''}“{self.map.title(key)}”"
                n = len(self.map.state.linked(key))
                text += f" and {n} connected card{'s' if n > 1 else ''}" if n else ""
            self.from_label.setText(text)
            for b in self.about_btns:
                b.setVisible(bool(self.note) or (row is not None and row["role"] == "assistant"))
            self.fresh_btn.setVisible(bool(key))
        self.from_bar.setVisible(show)

    def _on_arranged(self):
        if self.note and not self.map.state.note(self.note):        # it was removed, or its writing taken back
            self.note = ""
        self._save_layout()
        self._render()

    def _save_layout(self):
        if self.chat_id is not None:
            self.db.save_layout(self.chat_id, {"at": self.at, "section": self.section, "note": self.note, **self.map.state.saved()})

    def _remember_style(self):
        """The next new map starts with the look that was chosen last."""
        for key in ("shape", "paint", "ground"):
            self.qs.setValue(f"map_{key}", getattr(self.map.state, key))

    def _arrangement(self, saved: dict | None = None) -> Arrangement:
        out = Arrangement({key: str(self.qs.value(f"map_{key}", "")) for key in ("shape", "paint", "ground")})
        # an older chat keeps the look it had: only a new one takes the last choice
        return Arrangement(saved) if saved else out

    def _name_map(self, name: str):
        if self.chat_id is not None:
            self._set_title(self.chat_id, name[:80])

    def _ask_map_name(self):
        if self.rows and self.view != "thread":
            self.show_page(self.chat_page)
            self.map.edit_map_name()
        else:
            self.rename_chat()

    def _new_note(self):
        if self._busy() or (not self.rows and not self.map.state.notes):
            return
        if self.view == "thread":
            self.set_view("map")
        self.show_page(self.chat_page)
        self.map.write_note()

    def ask_about(self, key: str):
        """The buttons beside "From ...": one click grows a new card from it."""
        if self._busy():
            return
        self.input.setPlainText(ABOUT[key])
        self.send()

    def _card_text(self, node: Node) -> str:
        """The whole answer behind a card, or one part of it, or a note."""
        row = self._row(node.answer_id)
        if not row:
            return node.body
        return f"## {node.title}\n\n{node.body}" if node.section else row["content"]

    def _copy_card(self, node: Node):
        QApplication.clipboard().setText(self._card_text(node))
        self.status_label.setText("Copied")

    def delete_card(self, node: Node):
        if self._busy() or not node.ask_id:
            return
        more = [n for n in node.everything() if not n.section]
        box = QMessageBox(QMessageBox.NoIcon, "Delete card", f"Delete “{node.title}”?", QMessageBox.Cancel, self)
        box.setInformativeText((f"The {len(more)} card{'s' if len(more) != 1 else ''} that grew from it "
                                f"go{'es' if len(more) == 1 else ''} too. " if more else "") + "This can't be undone.")
        yes = box.addButton("Delete", QMessageBox.DestructiveRole)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is not yes:
            return
        above = (self._row(node.ask_id) or {}).get("parent", 0)
        self.map.state.forget([node.key, *(n.key for n in node.everything())])
        self.db.delete_branch(node.ask_id)
        self.rows = self.db.get_tree(self.chat_id)
        self._follow(above)
        self._save_layout()
        self._render()

    def export_map(self):
        """The whole map as one picture, at reading size."""
        if not self.rows:
            QMessageBox.information(self, "Export", "This map is empty.")
            return
        chat = self.db.get_chat(self.chat_id)
        path, _ = QFileDialog.getSaveFileName(self, "Export the map", str(documents_dir() / f"{file_name(chat['title'])}.png"),
                                              "Picture (*.png)")
        if path:
            self.map.picture().save(path if path.endswith(".png") else path + ".png")
            self.status_label.setText(f"Saved to {path}")

    def show_performance(self, on: bool):
        self.show_page(self.perf if on else self.chat_page)

    def _toggle_performance(self):
        self.show_performance(self.pages.currentWidget() is not self.perf)

    def _toggle_models(self):
        self.show_page(self.chat_page if self.pages.currentWidget() is self.studio else self.studio)

    def _chat_with(self, name: str):
        """From the Models page: a new chat with this model."""
        if self._busy():
            return
        self.new_chat()
        self.set_mode("solo")
        self.model_combo.setCurrentText(name)

    # ------------------------------------------ what to make, and who does it
    def _choices(self, options, current: str, pick) -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for key, icon, name, about in options:
            a = menu.addAction(icons.icon(icon, theme.LINK if key == current else theme.MUTED), about)
            a.triggered.connect(lambda _=False, k=key: pick(k))
        return menu

    def _popup_above(self, menu: QMenu, button: IconButton):
        top = button.mapToGlobal(button.rect().topLeft())
        menu.popup(top - QPoint(0, menu.sizeHint().height() + 6))

    def _open_make_menu(self):
        self._popup_above(self._choices(MAKES, self.make, self.set_make), self.make_btn)

    def _open_mode_menu(self):
        menu = self._choices(MODES, self.mode, self.set_mode)
        menu.addSeparator()
        menu.addAction("Choose who works together", self.choose_team)
        self._popup_above(menu, self.mode_btn)

    def set_make(self, key: str):
        self.make = key
        _, icon, name, about = next(m for m in MAKES if m[0] == key)
        self.make_btn.icon_name = icon
        self.make_btn.setText(name)
        self.make_btn.lit = key != "chat"
        self.input.setPlaceholderText({"chat": "Ask anything, or drop a file here", "map": "What do you want to understand?", "word": "What should the document be about?",
                                       "slides": "What should the presentation be about?"}[key])
        self._fit_composer()

    def set_mode(self, key: str):
        if key != "solo" and len(self._team()) < 2:
            self.status_label.setText("This needs at least two models. Download another one on the Models page (Ctrl+M).")
            key = "solo"
        self.mode = key
        self._show_mode()

    def _team(self) -> list[str]:
        """The chosen models that are still installed, or a sensible default."""
        team = [m for m in self.team if m in self.models]
        if len(team) < 2 or self.lead not in team:
            team, self.lead = default_team(self.models)
            self.team = list(team)
        return team

    def _show_mode(self):
        _, icon, name, _ = next(m for m in MODES if m[0] == self.mode)
        together = self.mode != "solo"
        self.mode_btn.icon_name = icon if together else "users"
        n = len(self._team()) if together else 0
        self.mode_btn.setText(f"{name}: {n} models" if together else name)
        self.mode_btn.setToolTip("Taking part: " + ", ".join(self.models[m].label for m in self._team())
                                 + f". Led by {self.models[self.lead].label}." if together else
                                 "Use one model, or let several work together")
        self.mode_btn.lit = together
        self.model_combo.setVisible(not together)
        self._fit_composer()

    def choose_team(self):
        if len(self.models) < 2:
            self.status_label.setText("You need at least two models for this. Download another one on the Models page (Ctrl+M).")
            return
        dialog = TeamDialog(self.models, self._team(), self.lead, self)
        if dialog.exec() == TeamDialog.Accepted:
            self.team, self.lead = dialog.team(), dialog.lead()
            self.qs.setValue("team", "\n".join(self.team))
            self.qs.setValue("lead", self.lead)
            if self.mode == "solo":
                self.mode = "team"
            self._show_mode()

    def _on_web(self, on: bool):
        self.status_label.setText("Web is on: your questions are searched online." if on else "Web is off: nothing leaves this laptop.")

    def _fit_composer(self):
        """In a narrow window the buttons keep their icons and drop their words."""
        if not hasattr(self, "mode_btn"):
            return
        wide = self.composer.width() >= 690
        room = self.center.width() >= 780
        self.view_switch.compact = not room
        self.view_switch.setFixedWidth(246 if room else 132)
        proj = self.project.name if self.project else "none"
        self.web_btn.setText("Web" if wide else "")
        self.make_btn.setText(next(m[2] for m in MAKES if m[0] == self.make) if wide or self.make != "chat" else "")
        self.project_btn.setText(f"Project: {proj}" if wide or self.project else "")

    def set_theme(self, mode: str):
        """Switch light / dark / system with one dissolve over the whole window."""
        if self._switching_theme:
            return
        self._switching_theme = True
        bar = self.chat.scroll.verticalScrollBar()
        at = bar.value()

        def change():
            theme.install(QApplication.instance(), mode)
            for b in (self.attach_btn, self.project_btn, self.web_btn, self.make_btn, self.mode_btn):
                b.on = "BG" if theme.NAME == "light" else "SURFACE2"
            self.chat.rebuild()
            self.map.refresh_theme()
            self._show_docs()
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
        self.sidebar.setVisible(self.qs.value("sidebar", "true") == "true")
        self.set_view(str(self.qs.value("view", "map")))
        self.length_switch.set_value(self.qs.value("length", "short"))
        self.team = [m for m in str(self.qs.value("team", "")).split("\n") if m]
        self.lead = str(self.qs.value("lead", ""))
        self.mode = str(self.qs.value("mode", "solo"))
        if self.mode not in [m[0] for m in MODES]:
            self.mode = "solo"
        QApplication.instance().styleHints().colorSchemeChanged.connect(self._system_theme_changed)

    def closeEvent(self, event):
        self.qs.setValue("geometry", self.saveGeometry())
        self.qs.setValue("temperature", self.temperature())
        self.qs.setValue("num_ctx", self.num_ctx())
        self.qs.setValue("system_prompt", self.system_edit.toPlainText())
        self.qs.setValue("auto_title", "true" if self.auto_title_action.isChecked() else "false")
        self.qs.setValue("text_px", self.chat.base_px)
        self.qs.setValue("mode", self.mode)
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
        if self.read_worker:
            self.read_worker.stopped = True
        if self.studio.task:
            self.studio.task.stop()
        wait_for_all()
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
        elif self.map.cancel():
            pass
        elif self.pages.currentWidget() is not self.chat_page:
            self.show_page(self.chat_page)
        elif self._busy():
            self.send_or_stop()

    def _use_prompt(self, text: str, kind: str = "chat"):
        if kind == "file":
            self.attach_files()
            return
        self.set_make(kind)
        self.input.setPlainText(text)
        self.input.setFocus()
        cur = self.input.textCursor()
        cur.movePosition(cur.MoveOperation.End)
        self.input.setTextCursor(cur)

    def report_answer(self):
        """The stores ask for a way to report what a model wrote. This only opens a web page with an
        empty form: nothing from the chat is sent."""
        box = QMessageBox(QMessageBox.NoIcon, "Report a harmful answer", "Tell the developer about a harmful answer", QMessageBox.Cancel, self)
        box.setInformativeText("The answers come from the AI model on your computer, not from a service. The report form opens in your browser "
                               "and is public. Nothing is filled in for you: write which model it was and what was wrong.")
        go = box.addButton("Open the form", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is go:
            QDesktopServices.openUrl(QUrl(REPORT_URL))

    def _about(self):
        QMessageBox.about(
            self, f"About {APP_NAME}",
            f"<b>{APP_NAME} {__version__}</b><br>A desktop app for working with your own "
            f"local models.<br>Everything stays on this computer unless you switch Web on.<br><br>"
            f"The answers are written by AI models and can be wrong. Check what matters.",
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
        self.set_mode("solo")                   # a test is about one model on its own
        self.web_btn.setChecked(False)
        self.input.setPlainText(text)
        self.send()
        return True

    # ------------------------------------------------------------- models
    def refresh_models(self):
        self.status_label.setText("Connecting to Ollama")
        self.model_worker = ModelListWorker(self.host)
        self.model_worker.details.connect(self._on_model_details)
        self.model_worker.done.connect(self._on_models)
        self.model_worker.failed.connect(self._on_models_failed)
        self.model_worker.start()

    def _on_model_details(self, models: dict):
        self.models = models
        self.studio.set_models(models)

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
        self._show_own_settings(self.model_combo.currentText())
        self.set_mode(self.mode)
        self.status_label.setText(f"Connected to Ollama, {len(names)} model{'s' if len(names) != 1 else ''} installed")
        if not names:
            self.ollama_error = "Ollama is running but has no models yet. Open Models (Ctrl+M) and download one, for example qwen2.5-coder:1.5b."
        self._render()

    def _on_models_failed(self, err: str):
        self.ollama_error = (
            f"Can't reach Ollama at {self.host}.\n"
            f"{START_OLLAMA}\n\n"
            f"Details: {err}"
        )
        self.status_label.setText("Ollama not reachable")
        self._render()

    def _show_own_settings(self, name: str):
        """A model made on the Models page brings its own settings; say so where the sliders are."""
        info = self.models.get(name)
        own = info.options if info else {}
        text = ""
        if info and info.custom:
            bits = ["instructions"] if info.system else []
            bits += [f"temperature {own['temperature']:.1f}"] if "temperature" in own else []
            bits += [f"context length {own['num_ctx']:,}"] if "num_ctx" in own else []
            text = f"{info.label} brings its own {', '.join(bits)}. Change those on the Models page." if bits else ""
        self.own_note.setText(text)
        self.own_note.setVisible(bool(text))

    def _on_model_changed(self, name: str):
        self._show_own_settings(name)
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
        if self.pages.currentWidget() is not self.chat_page:
            self.title_label.setText("Performance" if self.pages.currentWidget() is self.perf else "Models")
            self.rename_btn.hide()
            self.delete_btn.hide()
            return
        title = "New chat"
        if self.chat_id is not None:
            chat = self.db.get_chat(self.chat_id)
            if chat:
                title = chat["title"]
        self.title_label.setText(title)
        for b in (self.rename_btn, self.delete_btn):
            b.setVisible(self.chat_id is not None)

    def new_chat(self):
        if self._busy():
            return
        self.show_performance(False)
        self.chat_id = None
        self.rows = []
        self.map.state = self._arrangement()
        self._follow(0)
        self.attachments = []
        self.docs = []
        self._stop_reading()
        self.last_info = None
        self.set_make("chat")
        self._show_docs()
        self._update_context_label()
        self.chat_list.clearSelection()
        self.system_edit.blockSignals(True)
        self.system_edit.setPlainText(self.default_system)
        self.system_edit.blockSignals(False)
        self._update_title()
        self._render(fresh=True)
        self.input.setFocus()

    def _on_chat_clicked(self, chat_id: int):
        if chat_id == self.chat_id and self.pages.currentWidget() is self.chat_page:
            return
        if self._busy():
            self._select_current_chat()
            return
        self.open_chat(chat_id)

    def _select_current_chat(self):
        """Put the highlight back on the chat that is open."""
        for i in range(self.chat_list.count()):
            if self.chat_list.item(i).data(Qt.UserRole) == self.chat_id is not None:
                self.chat_list.setCurrentRow(i)
                return
        self.chat_list.setCurrentRow(-1)

    def open_chat(self, chat_id: int):
        chat = self.db.get_chat(chat_id)
        if not chat:
            return
        self.show_performance(False)
        self.chat_id = chat_id
        self.rows = self.db.get_tree(chat_id)
        left = self.db.get_layout(chat_id)
        self.map.state = self._arrangement(left)
        at = left.get("at", 0)
        if left.get("note") and self.map.state.note(left["note"]):
            self._follow(0, note=left["note"])
        else:
            self._follow(at if self._row(at) else self.rows[-1]["id"] if self.rows else 0, left.get("section", ""))
        self.attachments = []
        self._stop_reading()
        self.docs = [self._document(d) for d in self.db.get_documents(chat_id)]
        self._show_docs()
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
        self._render(scroll_bottom=True, fresh=True)

    def rename_chat(self, chat_id: int | None = None):
        item = self.chat_list.currentItem()
        if chat_id is None and self.chat_list.hasFocus() and item:
            chat_id = item.data(Qt.UserRole)        # F2 while moving through the list
        cid = self.chat_id if chat_id is None else chat_id
        chat = self.db.get_chat(cid) if cid is not None else None
        if not chat:
            return
        text, ok = QInputDialog.getText(self, "Rename chat", "Name of this chat", text=chat["title"])
        if ok and text.strip():
            self._set_title(cid, text.strip()[:80])

    def delete_chat(self, chat_id: int | None = None):
        cid = self.chat_id if chat_id is None else chat_id
        chat = self.db.get_chat(cid) if cid is not None else None
        if not chat or (cid == self.chat_id and self._busy()):
            return
        box = QMessageBox(QMessageBox.NoIcon, "Delete chat", f"Delete “{chat['title']}”?",
                          QMessageBox.Cancel, self)
        box.setInformativeText("Its messages are removed from this laptop. This can't be undone.")
        yes = box.addButton("Delete", QMessageBox.DestructiveRole)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is not yes:
            return
        self.db.delete_chat(cid)
        if cid == self.chat_id:
            self.new_chat()
        self.reload_chat_list()

    def export_chat(self):
        if not self.rows:
            QMessageBox.information(self, "Export", "This chat is empty.")
            return
        chat = self.db.get_chat(self.chat_id) if self.chat_id else None
        name = (chat["title"] if chat else "chat").replace("/", "-")
        path, _ = QFileDialog.getSaveFileName(self, "Export chat", f"{name}.md", "Markdown (*.md)")
        if not path:
            return
        lines = [f"# {name}", ""]
        for m in self.rows:                     # every branch, in the order it was asked
            up = self._row(m["parent"])
            about = m["meta"].get("section") or ""
            if m["role"] == "user" and up and up["id"] != m["id"] - 1:
                about = about or " ".join(up["content"].split())[:60] + "…"
            lines += [f"## {'You' if m['role'] == 'user' else 'Assistant'}" + (f" (about: {about})" if about and m["role"] == "user" else ""),
                      "", m["content"], ""]
        Path(path).write_text("\n".join(lines), encoding="utf-8")
        self.status_label.setText(f"Exported to {path}")

    # --------------------------------------------------------- attachments
    def attach_files(self):
        start = str(self.qs.value("attach_dir", "") or home())
        paths, _ = QFileDialog.getOpenFileNames(self, "Attach files", start, FILTER)
        if paths:
            self.qs.setValue("attach_dir", str(Path(paths[0]).parent))
            self.attach_paths([Path(p) for p in paths])

    def attach_paths(self, paths: list[Path]):
        """Small text files are pasted into the next message. Everything else is read as a
        document that stays with the chat, so a long one can be searched instead of cut off."""
        to_read = []
        for path in paths:
            if not path.is_file():
                self.status_label.setText(f"{path.name} is a folder. Open it as a project instead (Ctrl+Shift+O).")
                continue
            ext, size = path.suffix.lower(), path.stat().st_size
            small = size <= MAX_ATTACH_BYTES and size / 3.5 < self.num_ctx() * 0.4
            if ext in DOCUMENTS or ext in OLD_OFFICE or not small or b"\0" in path.read_bytes()[:4096]:
                if all(d.path != str(path) for d in self.docs):
                    to_read.append(path)
            elif path not in self.attachments:
                self.attachments.append(path)
        if to_read:
            if self.read_worker and self.read_worker.isRunning():
                self.read_worker.paths += to_read       # the loop picks them up
            else:
                self.read_worker = w = ReadWorker(to_read)
                w.read.connect(lambda doc, w=w: self._on_read(w, doc))
                w.problem.connect(lambda text, w=w: self._on_read_problem(w, text))
                w.progress.connect(lambda text, w=w: self._on_reading(w, text))
                w.finished.connect(lambda w=w: w.start() if w.paths and not w.stopped else self._on_reading(w, ""))
                self.reading = f"Reading {to_read[0].name}"
                w.start()
        self.show_page(self.chat_page)
        self._show_docs()
        self.input.setFocus()

    def _on_reading(self, worker, text: str):
        if worker is not self.read_worker:
            return
        self.reading = text
        self._show_docs()
        if not text and self.waiting_to_send:
            self.waiting_to_send = False
            self.send()

    def _on_read(self, worker, doc: Document):
        if worker is not self.read_worker:
            return
        self.docs.append(doc)
        if doc.note:
            self.status_label.setText(doc.note)

    def _on_read_problem(self, worker, text: str):
        if worker is self.read_worker:
            self.waiting_to_send = False
            QMessageBox.information(self, "Couldn't read this file", text)

    def _stop_reading(self):
        if self.read_worker:
            self.read_worker.stopped = True
            self.read_worker = None
        self.reading, self.waiting_to_send = "", False

    @staticmethod
    def _document(row: dict) -> Document:
        ext = Path(row["name"]).suffix.lower()
        kind = "page" if ext == ".pdf" else "slide" if ext == ".pptx" else "text"
        return Document(row["name"], row["pages"], row["path"], kind, id=row["id"])

    def _show_docs(self):
        self.doc_bar.show_items(self.docs, self.attachments, self.reading, quick=not self.messages or
                                any(not d.id for d in self.docs))

    def remove_document(self, i: int):
        if self._busy() or i >= len(self.docs):
            return
        doc = self.docs.pop(i)
        if doc.id:
            self.db.delete_document(doc.id)
        self._show_docs()

    def remove_file(self, i: int):
        if i < len(self.attachments):
            self.attachments.pop(i)
        self._show_docs()

    def _doc_action(self, key: str):
        if key == "text":
            self.save_document_text()
        elif not self._busy():
            self.input.setPlainText(QUICK[key])
            self.send()

    def save_document_text(self):
        """The exact words of the documents, straight from the files."""
        name = Path(self.docs[0].name).stem if len(self.docs) == 1 else "documents"
        path, _ = QFileDialog.getSaveFileName(self, "Save the text", str(documents_dir() / f"{name}.txt"), "Text (*.txt)")
        if path:
            text = "\n\n".join((f"===== {d.name} =====\n\n" if len(self.docs) > 1 else "") + d.text() for d in self.docs)
            Path(path).write_text(text + "\n", encoding="utf-8")
            self.status_label.setText(f"Saved {sum(d.words for d in self.docs):,} words to {path}")

    def dragEnterEvent(self, e):
        if any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.attach_paths([Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()

    # ------------------------------------------------------- saving answers
    def save_answer(self, kind: str, text: str):
        ext, what, _ = FORMATS[kind]
        chat = self.db.get_chat(self.chat_id) if self.chat_id else None
        name = file_name(title_of(text, chat["title"].rstrip("…") if chat else what))
        path, _ = QFileDialog.getSaveFileName(self, "Save answer", str(documents_dir() / (name + ext)), f"{what} (*{ext})")
        if not path:
            return
        path = path if path.endswith(ext) else path + ext
        self.save_task = Task(lambda _: save_as(kind, text, path))
        self.save_task.done.connect(lambda _: self.status_label.setText(f"Saved to {path}"))
        self.save_task.failed.connect(lambda err: QMessageBox.warning(self, "Couldn't save", err))
        self.save_task.start()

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
        # streaming_text covers the moment between "the request is ready" and "it is sent"
        if self.streaming_text is not None or (self.worker and self.worker.isRunning()) or \
                (self.prepare_worker and self.prepare_worker.isRunning()):
            self.status_label.setText("Wait for the reply to finish, or press Stop (Esc).")
            return True
        return False

    def send_or_stop(self):
        if not self._busy():
            self.send()
            return
        if self.worker and self.worker.isRunning():
            self.worker.stop()
        else:
            self._cancel_prepare = True         # still being put together: don't send it
        self.send_btn.setEnabled(False)
        self.status_label.setText("Stopping")

    def send(self):
        text = self.input.toPlainText().strip()
        if self.reading:
            self.waiting_to_send = True
            self.status_label.setText("Sending as soon as the document has been read")
            return
        new_docs = [d for d in self.docs if not d.id]
        if not text and new_docs:
            text = QUICK["summary"]
        files = self._read_attachments()
        if not text and not files:
            return
        model = self.model_combo.currentText() if self.mode == "solo" else self.lead
        if not model:
            QMessageBox.warning(self, "No model", self.ollama_error or "No model selected yet.")
            return
        content = (text + "\n\n" + files).strip() if files else text

        if self.chat_id is None:
            source = text if text and text not in QUICK.values() else (
                new_docs[0].name if new_docs else text or self.attachments[0].name)
            self.chat_id = self.db.create_chat(
                model=model, system_prompt=self.system_edit.toPlainText(), title=first_title(source),
                project=str(self.project.root) if self.project else "")
            self.reload_chat_list()
            self._update_title()
        for d in new_docs:
            d.id = self.db.add_document(self.chat_id, d.name, d.path, d.pages)
        meta = {"files": [d.name for d in new_docs]} if new_docs else {}
        if self.make != "chat":
            meta["make"] = self.make            # so that "Try again" makes the same kind of thing
        if self.section:
            meta["section"] = self.section
        if self.note:
            meta["note"], meta["about"] = self.note, self.map.state.note(self.note)["text"]
        if also := self._connected():
            meta["also"] = also
        self._grow("user", content, meta)
        self.input.clear()
        self.map._auto = True                   # look at the new card, wherever you were looking before
        self.attachments = []
        self._show_docs()
        self._start_generation(model)

    def regenerate(self):
        if self._busy() or not self.messages:
            return
        row = self._row(self.at)
        if row and row["role"] == "assistant":
            ask = self._row(row["parent"])
            if ask is None:
                return
            if any(m["parent"] == row["id"] for m in self.rows):
                # other cards grew from this answer: keep it, and answer again on a branch beside it
                self._follow(ask["parent"])
                self._grow("user", ask["content"], ask["meta"])
            else:
                self.db.delete_branch(row["id"])
                self.rows.remove(row)
                self._follow(ask["id"])
        if not self.messages or self.messages[-1][0] != "user":
            return
        self._start_generation(self.model_combo.currentText() if self.mode == "solo" else self.lead)

    def _grow(self, role: str, content: str, meta: dict | None = None):
        """Add a message at the end of the current path."""
        mid = self.db.add_message(self.chat_id, role, content, meta, parent=self.at)
        self.rows.append({"id": mid, "role": role, "content": content, "meta": meta or {}, "parent": self.at})
        self._follow(mid)
        self._save_layout()

    def _own_system(self) -> bool:
        """Did the user write instructions for this chat, or are they the ones Plevel starts with?"""
        return self.system_edit.toPlainText().strip() not in ("", DEFAULT_SYSTEM_PROMPT)

    def _start_generation(self, model: str):
        self.streaming_text = ""
        self.ollama_error = None
        self.token_count = 0
        self.t_start = time.time()
        self._cancel_prepare = False
        self.pending_model = model
        self.live_steps, self.job_meta = [], None
        self._thought = 0
        self.progress = Progress(self.pace)
        self.chat.progress = self.map.progress = self.progress
        self.mark.busy("think")
        self._set_generating(True)
        make = self.making = self.extras.get(len(self.messages) - 1, {}).get("make", "chat")
        self.set_make("chat")                   # a document is asked for once, not for every message after it
        if self.docs or make != "chat" or self.web_btn.isChecked() or self.mode != "solo":
            self._start_job(model, make)
            return
        self.status_label.setText("Reading your project" if self.project else "")
        info = self.models.get(model)
        system = instructions(info, self.system_edit.toPlainText(), self._own_system())
        length = LENGTH[self.length_switch.value()]
        self.prepare_worker = PrepareWorker(self.project, f"{system}\n\n{length}".strip(), self._history(),
                                            self._options(model)["num_ctx"])
        self.prepare_worker.ready.connect(self._on_prepared)
        self.prepare_worker.failed.connect(self._on_prepare_failed)
        self.prepare_worker.start()
        self._render(scroll_bottom=True)

    def _options(self, model: str) -> dict:
        """The sliders, unless the model brings its own settings."""
        info = self.models.get(model)
        return {"temperature": self.temperature(), "num_ctx": self.num_ctx(), **(info.options if info else {})}

    def _start_job(self, model: str, make: str):
        """Documents, web, files to make, or several models: see jobs.py."""
        own = self._own_system()
        coding = not self.docs and make == "chat" and not self.web_btn.isChecked()
        job = Job(
            question=self.messages[-1][1], history=self._history()[:-1], lead=model,
            team=self._team() if self.mode != "solo" else [], mode=self.mode, make=make,
            web=self.web_btn.isChecked(), docs=list(self.docs), project=self.project,
            system=self.system_edit.toPlainText() if own or coding else GENERAL_PROMPT, own_system=own,
            length=self.length_switch.value(), num_ctx=self.num_ctx(), temperature=self.temperature(),
            models=dict(self.models), out_dir=documents_dir())
        self.worker = JobWorker(job, self.host, self.progress)
        self.worker.token.connect(self._on_token)
        self.worker.step.connect(self._on_step)
        self.worker.result.connect(self._on_result)
        self.worker.finished_ok.connect(self._on_finished)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()
        self.status_label.setText("")
        self._render(scroll_bottom=True)

    def _on_step(self, i: int, step: dict):
        while len(self.live_steps) <= i:
            self.live_steps.append(step)
        self.live_steps[i] = step
        if step["state"] == "run":
            who = self.models[step["model"]].label if step["model"] in self.models else ""
            self.status_label.setText(f"{step['title']}{f', {who}' if who else ''}"[:140])
            self.mark.busy(step["kind"] if step["kind"] in ("web", "read") else "think")
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _on_result(self, meta: dict):
        self.job_meta = meta

    def _on_thinking(self, piece: str):
        """Some models reason silently first. Show that something is happening."""
        self._thought += len(piece.split())
        if not self.streaming_text:
            self.status_label.setText(f"Thinking it over, {self._thought:,} words so far")

    def _on_prepared(self, msgs: list, info: dict):
        if self._cancel_prepare:
            self.streaming_text = None
            self._set_generating(False)
            self.status_label.setText("Stopped")
            self._render()
            return
        self.last_info = info
        self._update_context_label()
        self.worker = ChatWorker(self.pending_model, msgs, self._options(self.pending_model), self.host,
                                 self.progress, f"answer/chat/{self.length_switch.value()}")
        self.worker.thinking.connect(self._on_thinking)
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
        for w in (self.model_combo, self.mode_btn, self.make_btn, self.web_btn):
            w.setEnabled(not on)
        self.speed_trace.setVisible(False)
        if on:
            self.speed, self._token_times = [], []
        else:
            self._speed_timer.stop()
            self.mark.settle()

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
        meta, self.job_meta, self.live_steps = self.job_meta, None, []
        if full.strip():
            meta = meta or {"model": self.pending_model}
            if meta.get("model") in self.models:
                meta["model"] = self.models[meta["model"]].label
            if self.chat_id is not None:
                self._grow("assistant", full, meta)
        self._set_generating(False)
        if meta and meta.get("steps"):
            self.status_label.setText(f"Done in {seconds(elapsed)}" + (
                ". The answer reached its length limit; ask it to continue." if meta.get("cut") else ""))
            if not self.isActiveWindow():
                QApplication.alert(self)        # these can take minutes, so say when it is ready
        else:
            self.status_label.setText(
                f"{self.token_count} tokens in {elapsed:.1f} s, {tps:.1f} per second")
        self._show_docs()
        self._render()
        self.reload_chat_list()
        self.reply_done.emit(full, tps, self.pending_model)
        if (self.auto_title_action.isChecked() and len(self.messages) == 2
                and self.chat_id is not None):
            self.title_worker = TitleWorker(self.model_combo.currentText(), self.messages[0][1], self.host,
                                            self._options(self.model_combo.currentText())["num_ctx"])
            cid = self.chat_id
            self.title_worker.title.connect(lambda t, cid=cid: self._set_title(cid, t))
            self.title_worker.start()

    def _show_map_name(self):
        """Printed on the ground of the map, once it says more than the first question already does."""
        chat = self.db.get_chat(self.chat_id) if self.chat_id is not None else None
        asked = next((m["content"] for m in self.rows if m["role"] == "user"), "")
        self.map.set_name(chat["title"] if chat else "", bool(chat) and chat["title"] not in ("New chat", first_title(asked)))

    def _set_title(self, chat_id: int, title: str):
        self.db.rename_chat(chat_id, title)
        self.reload_chat_list()
        if chat_id == self.chat_id:
            self._update_title()
            self._show_map_name()

    def _on_failed(self, err: str):
        # If some text arrived, finished_ok follows and finishes the UI reset.
        self.ollama_error = f"Request failed: {err}"
        if not self.streaming_text:
            self.streaming_text = None
            self.live_steps, self.job_meta = [], None
            self._set_generating(False)
            self._render()
            self.reply_done.emit("", 0.0, self.pending_model)
        self.status_label.setText("Error: " + err.splitlines()[0][:120])

    # ------------------------------------------------------------ project
    def open_project_dialog(self):
        if self._busy():
            return
        start = str(self.project.root.parent) if self.project else str(home())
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
        self._fit_composer()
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
        self._fit_composer()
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
    def _render(self, scroll_bottom: bool = False, fresh: bool = False):
        """Bring the map and the reading view in line. While an answer is being written, only the
        one you can see is updated; both are complete again at the end."""
        writing = self.streaming_text is not None
        err = None if writing else self.ollama_error
        empty = not self.rows and not writing and not self.map.state.notes
        self.body.setCurrentWidget(self.welcome if empty else self.split)
        self.welcome.set_error(err or "")
        self.error_bar.setText(err or "")
        self.error_bar.setVisible(bool(err) and not empty and self.view == "map")
        live = None
        if writing:
            live = {"ask": self.at, "text": self.streaming_text, "steps": self.live_steps, "make": self.making,
                    "waking": self.progress.waking()}
        if self.view != "map" or not writing or fresh:
            self.chat.sync(self.messages, self.streaming_text, (self.pending_model if writing else "")
                           or self.model_combo.currentText() or "assistant", error=err, extras=self.extras, steps=self.live_steps)
            if scroll_bottom:
                self.chat.scroll_to_bottom()
        if self.view != "thread" or not writing or fresh:
            self.map.show_tree(self.rows, self._card_key(), live, fresh)
            self._show_map_name()
        self._show_from()
        self._show_view_switch()
