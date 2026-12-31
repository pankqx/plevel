"""The Models page: make a model your own, download new ones, delete old ones. And the dialog
that picks who works together in Compare and Team."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QRadioButton, QSlider, QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from . import motion, theme
from .ollama_client import (
    ModelInfo, Stopped, clean_name, create_model, delete_model, is_deep, pull_model,
)
from .task import Task

STARTERS = {
    "Concise helper": "Answer in as few words as possible. Give the answer first. No introductions, no closing "
                      "remarks, no repeating the question. Use a list only when there are three or more items.",
    "My project partner": "You help me with my own projects. Be direct and practical.\n\nAlways keep in mind about me and "
                          "my work:\n- \n- \n- ",
    "Document writer": "You write clear documents in plain English: short sentences, no buzzwords, a heading for every "
                       "topic. Never invent facts, names or numbers; write [to fill in] where something is missing.",
    "Strict code reviewer": "You review code. List only real problems, worst first. For each: what breaks, why, and the "
                            "smallest fix as code. If the code is fine, say so in one line.",
}


def size_text(n: int) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB" if n else ""


def default_team(models: dict[str, ModelInfo]) -> tuple[list[str], str]:
    """Up to three downloaded models: the biggest all-rounder leads, then the best coder."""
    pool = [m for m in models.values() if not m.custom and not is_deep(m.name)] or list(models.values())
    pool.sort(key=lambda m: -m.size)
    if not pool:
        return [], ""
    lead = next((m for m in pool if not m.coder), pool[0])
    others = sorted((m for m in pool if m is not lead), key=lambda m: (not m.coder, -m.size))
    return [lead.name] + [m.name for m in others[:2]], lead.name


class _ModelRow(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(100, 54 if index.data(Qt.UserRole) else 34)

    def paint(self, p: QPainter, option, index):
        info: ModelInfo | None = index.data(Qt.UserRole)
        r = QRectF(option.rect).adjusted(0, 1, 0, -1)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if info is None:
            p.setFont(theme.font(13, 500))
            p.setPen(QColor(theme.MUTED))
            p.drawText(r.adjusted(12, 0, 0, -5), Qt.AlignLeft | Qt.AlignBottom, index.data(Qt.DisplayRole))
            p.restore()
            return
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.SURFACE3 if option.state & QStyle.State_Selected else theme.SURFACE))
            p.drawRoundedRect(r, theme.R_MD, theme.R_MD)
        text = r.adjusted(12, 7, -10, -7)
        p.setFont(theme.font(14, 600))
        p.setPen(QColor(theme.TEXT))
        p.drawText(text, Qt.AlignLeft | Qt.AlignTop, p.fontMetrics().elidedText(info.label, Qt.ElideRight, int(text.width())))
        p.setFont(theme.font(12))
        p.setPen(QColor(theme.MUTED))
        p.drawText(text, Qt.AlignLeft | Qt.AlignBottom,
                   p.fontMetrics().elidedText(describe_line(info), Qt.ElideRight, int(text.width())))
        p.restore()


def describe_line(info: ModelInfo) -> str:
    if info.custom:
        return f"Built on {info.parent.removesuffix(':latest')}"
    bits = [size_text(info.size), f"{info.params} parameters" if info.params else "", "for code" if info.coder else ""]
    return ", ".join(b for b in bits if b) or "Installed"


class ModelsPage(QWidget):
    changed = Signal()              # models were added, edited or removed
    use_model = Signal(str)

    def __init__(self, host: str, parent=None):
        super().__init__(parent)
        self.host = host
        self.models: dict[str, ModelInfo] = {}
        self.task: Task | None = None
        self.editing = ""           # the model being edited, "" for a new one
        self._want = ""             # select this one when the list comes back
        outer = QHBoxLayout(self)
        outer.setContentsMargins(28, 6, 28, 20)
        outer.addStretch(1)
        column = QWidget()
        column.setMaximumWidth(1000)
        outer.addWidget(column, 100)
        outer.addStretch(1)
        lay = QHBoxLayout(column)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(36)
        lay.addWidget(self._build_left())
        lay.addWidget(self._build_right(), 1)

    # ---- layout -------------------------------------------------------
    def _build_left(self) -> QWidget:
        side = QWidget()
        side.setFixedWidth(290)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.new_btn = QPushButton("Make a new model")
        self.new_btn.setObjectName("primary")
        self.new_btn.setCursor(Qt.PointingHandCursor)
        self.new_btn.clicked.connect(lambda: self.start_new())
        lay.addWidget(self.new_btn)
        self.list = QListWidget()
        self.list.setItemDelegate(_ModelRow(self.list))
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.currentItemChanged.connect(self._picked)
        lay.addWidget(self.list, 1)

        label = QLabel("Download a model")
        label.setObjectName("section")
        lay.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.pull_edit = QLineEdit()
        self.pull_edit.setPlaceholderText("Name from ollama.com/library")
        self.pull_edit.returnPressed.connect(self.pull)
        self.pull_btn = QPushButton("Get")
        self.pull_btn.clicked.connect(self.pull)
        row.addWidget(self.pull_edit, 1)
        row.addWidget(self.pull_btn)
        lay.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.pull_note = QLabel("Up to about 4 GB runs well on a 4 GB graphics card. Bigger ones work, but slowly.")
        self.pull_note.setObjectName("tiny")
        self.pull_note.setWordWrap(True)
        lay.addWidget(self.pull_note)
        return side

    def _build_right(self) -> QWidget:
        self.right = QStackedWidget()
        # --- a downloaded model
        about = QWidget()
        al = QVBoxLayout(about)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(10)
        self.about_title = QLabel()
        self.about_title.setObjectName("verdict")
        self.about_title.setWordWrap(True)
        self.about_text = QLabel()
        self.about_text.setObjectName("muted")
        self.about_text.setWordWrap(True)
        al.addWidget(self.about_title)
        al.addWidget(self.about_text)
        al.addSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(8)
        copy = QPushButton("Make my own version")
        copy.setObjectName("primary")
        copy.clicked.connect(lambda: self.start_new(self._current_name()))
        chat = QPushButton("Chat with it")
        chat.clicked.connect(lambda: self.use_model.emit(self._current_name()))
        self.about_delete = QPushButton("Delete")
        self.about_delete.clicked.connect(self.delete)
        for b in (copy, chat, self.about_delete):
            b.setCursor(Qt.PointingHandCursor)
            row.addWidget(b)
        row.addStretch(1)
        al.addLayout(row)
        al.addStretch(1)
        self.about = about
        self.right.addWidget(about)

        # --- the editor
        form = QWidget()
        fl = QVBoxLayout(form)
        fl.setContentsMargins(0, 0, 14, 0)
        fl.setSpacing(6)
        self.form_title = QLabel()
        self.form_title.setObjectName("verdict")
        fl.addWidget(self.form_title)
        hint = QLabel("You are changing how a model behaves: its instructions, its style, what it should always know. "
                      "That takes seconds. It does not get smarter or learn new facts by itself.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        fl.addWidget(hint)
        fl.addSpacing(10)

        def label(text: str, note: str = "", to=fl):
            w = QLabel(text)
            w.setObjectName("section")
            to.addWidget(w)
            if note:
                n = QLabel(note)
                n.setObjectName("tiny")
                n.setWordWrap(True)
                to.addWidget(n)

        top = QHBoxLayout()
        top.setSpacing(16)
        left, right = QVBoxLayout(), QVBoxLayout()
        label("Name", to=left)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("my-helper")
        left.addWidget(self.name_edit)
        label("Built on", to=right)
        self.base_combo = QComboBox()
        right.addWidget(self.base_combo)
        top.addLayout(left, 1)
        top.addLayout(right, 1)
        fl.addLayout(top)
        fl.addSpacing(12)

        row = QHBoxLayout()
        label("Instructions", to=row)
        row.addStretch(1)
        self.starter = QComboBox()
        self.starter.addItem("Start from an example")
        self.starter.addItems(STARTERS)
        self.starter.activated.connect(self._use_starter)
        row.addWidget(self.starter)
        fl.addLayout(row)
        self.system_edit = QPlainTextEdit()
        self.system_edit.setObjectName("sysedit")
        self.system_edit.setPlaceholderText("Who it is, how it should answer, and facts it should always know.\n"
                                            "Short, direct sentences work best with small models.")
        self.system_edit.setMinimumHeight(130)
        fl.addWidget(self.system_edit, 1)
        fl.addSpacing(12)

        label("Show it one good answer (optional)", "Small models copy an example better than they follow a rule.")
        ex = QGridLayout()
        ex.setHorizontalSpacing(10)
        self.ask_edit, self.reply_edit = QLineEdit(), QPlainTextEdit()
        self.reply_edit.setObjectName("sysedit")
        self.reply_edit.setFixedHeight(66)
        self.reply_edit.setTabChangesFocus(True)
        for i, (text, w) in enumerate((("When I write", self.ask_edit), ("It answers", self.reply_edit))):
            name = QLabel(text)
            name.setObjectName("muted")
            name.setContentsMargins(0, 9, 0, 0)     # level with the text inside the box
            ex.addWidget(name, i, 0, Qt.AlignTop | Qt.AlignLeft)
            ex.addWidget(w, i, 1)
        fl.addLayout(ex)
        fl.addSpacing(12)

        sliders = QHBoxLayout()
        sliders.setSpacing(28)
        self.temp, self.temp_value = self._slider(sliders, "Creativity", 0, 15, "0.2 for facts and code, 0.8 for ideas",
                                                  lambda v: f"{v / 10:.1f}")
        self.ctx, self.ctx_value = self._slider(sliders, "Memory for one chat", 2, 32, "More needs more RAM and is slower",
                                                lambda v: f"{v * 1024:,} tokens")
        fl.addLayout(sliders)
        fl.addSpacing(14)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.save_btn = QPushButton("Save model")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save)
        self.chat_btn = QPushButton("Chat with it")
        self.chat_btn.clicked.connect(lambda: self.use_model.emit(self.editing))
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self.delete)
        for b in (self.save_btn, self.chat_btn, self.delete_btn):
            b.setCursor(Qt.PointingHandCursor)
            row.addWidget(b)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        row.addWidget(self.note, 1)
        fl.addLayout(row)
        scroll = motion.SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(form)
        self.form = scroll
        self.right.addWidget(scroll)
        return self.right

    @staticmethod
    def _slider(to, title, lo, hi, note, show):
        box = QVBoxLayout()
        box.setSpacing(4)
        head = QHBoxLayout()
        name, value = QLabel(title), QLabel()
        name.setObjectName("section")
        value.setObjectName("muted")
        head.addWidget(name)
        head.addStretch(1)
        head.addWidget(value)
        box.addLayout(head)
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setFixedHeight(24)
        s.valueChanged.connect(lambda v: value.setText(show(v)))
        box.addWidget(s)
        tip = QLabel(note)
        tip.setObjectName("tiny")
        box.addWidget(tip)
        to.addLayout(box, 1)
        return s, value

    # ---- the list -----------------------------------------------------
    def set_models(self, models: dict[str, ModelInfo]):
        self.models = {n: m for n, m in models.items() if not is_deep(n)}
        keep = self._want or self._current_name()
        self._want = ""
        base = self.base_combo.currentText()
        self.base_combo.clear()
        self.base_combo.addItems(self.models)
        if base in self.models:
            self.base_combo.setCurrentText(base)
        self.list.blockSignals(True)
        self.list.clear()
        mine = [m for m in self.models.values() if m.custom]
        for title, group in (("Made by you", mine), ("Installed", [m for m in self.models.values() if not m.custom])):
            if group:
                head = QListWidgetItem(title)
                head.setFlags(Qt.NoItemFlags)
                self.list.addItem(head)
            for m in group:
                item = QListWidgetItem(m.label)
                item.setData(Qt.UserRole, m)
                self.list.addItem(item)
        self.list.setCurrentItem(None)
        self.list.blockSignals(False)
        names = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        at = next((i for i, m in enumerate(names) if m and m.name in (keep, keep + ":latest")), None)
        if self.right.currentWidget() is self.form and not self.editing and not keep:
            return                          # a new model is being written: leave it alone
        if at is None:
            at = next((i for i, m in enumerate(names) if m), None)
        if at is not None:
            self.list.setCurrentRow(at)
        else:
            self.start_new()

    def _current_name(self) -> str:
        item = self.list.currentItem()
        info = item.data(Qt.UserRole) if item else None
        return info.name if info else ""

    def _picked(self, item, _=None):
        info = item.data(Qt.UserRole) if item else None
        if info is None:
            return
        self.note.setText("")
        if not info.custom:
            self.about_title.setText(info.label)
            self.about_text.setText(describe_line(info) + ".\n\nThis model stays as it was built. To change how it "
                                    "behaves, make your own version: it reuses the same file, so it takes no extra space.")
            self.right.setCurrentWidget(self.about)
            return
        self.editing = info.name
        self.form_title.setText(f"Edit {info.label}")
        self.name_edit.setText(info.label)
        self._fill(info.parent, info.system, info.options, info.example)

    def _fill(self, base: str, system: str, options: dict, example: tuple[str, str]):
        if base and self.base_combo.findText(base) < 0:
            self.base_combo.addItem(base)
        if base:
            self.base_combo.setCurrentText(base)
        self.system_edit.setPlainText(system)
        self.ask_edit.setText(example[0])
        self.reply_edit.setPlainText(example[1])
        self.temp.setValue(round(options.get("temperature", 0.3) * 10))
        self.ctx.setValue(round(options.get("num_ctx", 8192) / 1024))
        self.chat_btn.setVisible(bool(self.editing))
        self.delete_btn.setVisible(bool(self.editing))
        self.right.setCurrentWidget(self.form)
        self.form.verticalScrollBar().setValue(0)

    def start_new(self, base: str = ""):
        self.list.blockSignals(True)
        self.list.setCurrentItem(None)
        self.list.blockSignals(False)
        self.editing = ""
        self.note.setText("")
        self.form_title.setText("Make a new model")
        self.name_edit.setText("my-" + base.split(":")[0].split("/")[-1] if base else "")
        self._fill(base or default_team(self.models)[1], "", {}, ("", ""))
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _use_starter(self, i: int):
        if i > 0:
            self.system_edit.setPlainText(STARTERS[self.starter.currentText()])
            self.starter.setCurrentIndex(0)

    # ---- actions ------------------------------------------------------
    def busy(self) -> bool:
        return bool(self.task and self.task.isRunning())

    def _run(self, fn, done, note: QLabel):
        self.task = Task(fn)
        self.task.done.connect(done)
        self.task.failed.connect(lambda err: self._failed(note, err))
        self.task.start()

    def _failed(self, note: QLabel, err: str):
        self._idle()
        note.setText(err[0].upper() + err[1:])

    def _idle(self):
        self.save_btn.setEnabled(True)
        self.pull_btn.setText("Get")
        self.pull_edit.setEnabled(True)
        self.bar.hide()

    def save(self):
        if self.busy():
            return
        name = clean_name(self.name_edit.text())
        base, system = self.base_combo.currentText(), self.system_edit.toPlainText()
        if not name or not base:
            self.note.setText("Give the model a name first." if not name else "Download a model to build on first.")
            return
        full = name if ":" in name else name + ":latest"
        there = self.models.get(full)
        if there and not there.custom:
            self.note.setText(f"{there.label} is a downloaded model. Choose a different name for yours.")
            return
        if there and full != self.editing and QMessageBox.question(
                self, "Replace model", f"You already have a model called {name}. Replace it?") != QMessageBox.Yes:
            return
        if base == full:
            self.note.setText("A model can't be built on itself. Pick another one under Built on.")
            return
        old = self.editing if self.editing and self.editing != full else ""
        options = {"temperature": self.temp.value() / 10, "num_ctx": self.ctx.value() * 1024}
        example = (self.ask_edit.text(), self.reply_edit.toPlainText())
        self.save_btn.setEnabled(False)
        self.note.setText("Saving")
        self.name_edit.setText(name)

        def work(task):
            create_model(self.host, name, base, system, options, example)
            if old:                             # a new name means: rename, not keep both
                delete_model(self.host, old)

        def done(_):
            self._idle()
            self.note.setText("Saved. It is in the model list now.")
            self._want = full
            self.changed.emit()
        self._run(work, done, self.note)

    def delete(self):
        name = self._current_name() or self.editing
        info = self.models.get(name)
        if not info or self.busy():
            return
        built = [m.label for m in self.models.values() if m.parent == name]
        text = ("Your instructions for it are lost." if info.custom else
                f"This frees {size_text(info.size)}. You can download it again later.")
        if built and not info.custom:
            text = f"{', '.join(built)} will keep working, because it holds on to the shared file."
        box = QMessageBox(QMessageBox.NoIcon, "Delete model", f"Delete {info.label}?", QMessageBox.Cancel, self)
        box.setInformativeText(text)
        yes = box.addButton("Delete", QMessageBox.DestructiveRole)
        box.exec()
        if box.clickedButton() is not yes:
            return

        def done(_):
            self._idle()
            self.editing = ""
            self.changed.emit()
        self._run(lambda task: delete_model(self.host, name), done,
                  self.note if info.custom else self.about_text)

    def pull(self):
        if self.busy():
            if self.pull_btn.text() == "Stop":
                self.task.stop()
            return
        name = self.pull_edit.text().strip().removeprefix("ollama pull ").removeprefix("ollama run ").strip()
        name = name.split("ollama.com/library/")[-1].strip("/ ")
        if not name:
            return
        self.pull_btn.setText("Stop")
        self.pull_edit.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.pull_note.setText(f"Asking for {name}")

        def work(task):
            try:
                pull_model(self.host, name, task.progress, lambda: task.stopped)
                return True
            except Stopped:
                return False

        def done(ok):
            self._idle()
            self.pull_note.setText(f"{name} is ready." if ok else "Stopped. Get it again later to continue where it left off.")
            if ok:
                self.pull_edit.clear()
                self._want = name if ":" in name else name + ":latest"
                self.changed.emit()
        self._run(work, done, self.pull_note)
        self.task.progressed.connect(self._show_pull)

    def _show_pull(self, text: str, share: float):
        self.pull_note.setText(text)
        if share >= 0:
            self.bar.setRange(0, 1000)
            self.bar.setValue(round(share * 1000))
        else:
            self.bar.setRange(0, 0)


class TeamDialog(QDialog):
    """Tick who takes part and choose who leads."""

    def __init__(self, models: dict[str, ModelInfo], team: list[str], lead: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Who works together")
        self.setMinimumWidth(500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(6)
        title = QLabel("Who works together")
        title.setObjectName("brand")
        lay.addWidget(title)
        text = QLabel("They work one after another, because one model at a time fits on your graphics card. Two or three "
                      "is a good number. The lead splits the work, compares the answers and writes the final one, so "
                      "pick your best all-rounder.")
        text.setObjectName("muted")
        text.setWordWrap(True)
        lay.addWidget(text)
        lay.addSpacing(10)
        grid = QGridLayout()
        grid.setVerticalSpacing(10)
        grid.setHorizontalSpacing(16)
        grid.setColumnStretch(1, 1)
        head = QLabel("Lead")
        head.setObjectName("tiny")
        grid.addWidget(head, 0, 2, Qt.AlignCenter)
        self.checks: dict[str, QCheckBox] = {}
        self.leads: dict[str, QRadioButton] = {}
        group = QButtonGroup(self)
        for i, (name, info) in enumerate(models.items(), 1):
            box = QCheckBox(info.label)
            box.setChecked(name in team)
            box.toggled.connect(self._update)
            about = QLabel(describe_line(info) if not is_deep(name) else "The big one, on llama-server")
            about.setObjectName("tiny")
            radio = QRadioButton()
            radio.setAccessibleName(f"{info.label} leads")
            radio.setChecked(name == lead)
            radio.toggled.connect(self._update)
            group.addButton(radio)
            grid.addWidget(box, i, 0)
            grid.addWidget(about, i, 1)
            grid.addWidget(radio, i, 2, Qt.AlignCenter)
            self.checks[name], self.leads[name] = box, radio
        lay.addLayout(grid)
        lay.addSpacing(10)
        self.hint = QLabel("")
        self.hint.setObjectName("error")
        lay.addWidget(self.hint)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = self.buttons.addButton("Use this team", QDialogButtonBox.AcceptRole)
        self.ok.setObjectName("primary")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self._update()

    def _update(self, *_):
        for name, radio in self.leads.items():
            if radio.isChecked() and not self.checks[name].isChecked():
                self.checks[name].setChecked(True)          # the lead always takes part
        ready = len(self.team()) >= 2 and bool(self.lead())
        self.ok.setEnabled(ready)
        self.hint.setText("" if ready else "Choose a lead." if len(self.team()) >= 2 else "Tick at least two models.")

    def team(self) -> list[str]:
        return [n for n, c in self.checks.items() if c.isChecked()]

    def lead(self) -> str:
        return next((n for n, r in self.leads.items() if r.isChecked()), "")
