"""What appears around an answer that took more than one step: the steps themselves, the web
sources, the finished file, and the documents waiting above the message box."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

from . import icons, motion, theme
from .controls import ElidedLabel, IconButton, mix

STEP_ICON = {"web": "globe", "read": "book-open", "plan": "git-branch", "work": "pencil",
             "judge": "scale", "file": "file-down"}


def seconds(s: float) -> str:
    s = round(s)
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60} s" if s % 60 else f"{s // 60} min"


class StepRow(QAbstractButton):
    """One line: what is happening, who does it, how it went. Click to read what was written."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.step: dict = {}
        self.open = False
        self.setFixedHeight(36)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.hover = motion.Glide(self, 0.0, motion.FAST)

    def show_step(self, step: dict, open_: bool):
        self.step, self.open = step, open_
        self.setCursor(Qt.PointingHandCursor if step.get("text") else Qt.ArrowCursor)
        self.setAccessibleName(f"{step['title']}. {step.get('model', '')} {step.get('note', '')}")
        self.update()

    def enterEvent(self, e):
        self.hover.to(1.0)

    def leaveEvent(self, e):
        self.hover.to(0.0)

    def paintEvent(self, _):
        s = self.step
        if not s:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        has_text = bool(s.get("text"))
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(theme.ACCENT), 1.5) if self.hasFocus() else Qt.NoPen)
        p.setBrush(mix(theme.SURFACE2, theme.SURFACE3, self.hover.value if has_text else 0.0))
        p.drawRoundedRect(r, theme.R_MD, theme.R_MD)
        state = s["state"]
        ink = {"run": theme.LINK, "fail": theme.DANGER, "wait": theme.SUBTLE}.get(state, theme.MUTED)
        icon = {"done": "check", "fail": "triangle-alert"}.get(state, STEP_ICON.get(s["kind"], "pencil"))
        icons.paint(p, icon, 11, 10, 16, ink)

        right = self.width() - 12
        if has_text:
            p.save()
            p.translate(right - 7, 18)
            p.rotate(90 if self.open else 0)
            icons.paint(p, "chevron-right", -7, -7, 14, theme.MUTED)
            p.restore()
        right -= 22                                     # room for the chevron, so notes line up
        note = s.get("note", "")
        if state == "done" and s.get("seconds", 0) >= 0.5:
            note = f"{note}, {seconds(s['seconds'])}" if note else seconds(s["seconds"])
        note = {"run": note or "working", "wait": "waiting"}.get(state, note)
        p.setFont(theme.font(13))
        fm = p.fontMetrics()
        note = fm.elidedText(note, Qt.ElideRight, int(self.width() * 0.42))
        note_w = fm.horizontalAdvance(note)
        p.setPen(QColor(theme.DANGER if state == "fail" else theme.MUTED))
        p.drawText(QRectF(right - note_w, 0, note_w + 2, 36), Qt.AlignLeft | Qt.AlignVCenter, note)

        room = right - note_w - 14 - 36
        who = s.get("model", "")
        p.setFont(theme.font(13, 600 if state == "run" else 500))
        p.setPen(QColor(theme.TEXT if state != "wait" else theme.MUTED))
        x = 36.0
        if who:                                         # "qwen2.5-coder:7b  Part 1: ..."
            name = p.fontMetrics().elidedText(who, Qt.ElideRight, int(room * 0.45))
            p.drawText(QRectF(x, 0, room, 36), Qt.AlignLeft | Qt.AlignVCenter, name)
            used = p.fontMetrics().horizontalAdvance(name) + 8
            x, room = x + used, room - used
            p.setFont(theme.font(13))
        title = s["title"]
        title = title[0].lower() + title[1:] if who and not title.startswith("Part ") and s["kind"] in ("plan", "judge", "read") else title
        if who and s["kind"] == "work" and title == "Answers the question":
            title = "answers the question"
        p.drawText(QRectF(x, 0, max(room, 0), 36), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(title, Qt.ElideRight, max(int(room), 0)))


class StepList(QWidget):
    """The steps of one answer. Open while they run; one summary line once it is done."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.steps: list[dict] = []
        self.live = False
        self.unfolded = False
        self.picked: dict[int, bool] = {}               # rows somebody opened or closed by hand
        self.rows: list[tuple[StepRow, QWidget]] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.head = IconButton("chevron-right", "", "", size=30, flush=True)
        self.head.clicked.connect(self._fold)
        lay.addWidget(self.head)
        self.box = QWidget()
        self.box_lay = QVBoxLayout(self.box)
        self.box_lay.setContentsMargins(0, 0, 0, 10)
        self.box_lay.setSpacing(4)
        lay.addWidget(self.box)
        self.hide()

    def _fold(self):
        self.unfolded = not self.unfolded
        self.show_steps(self.steps, self.live)

    def _toggle_row(self, i: int):
        if self.steps[i].get("text"):
            self.picked[i] = not self._is_open(i)
            self.show_steps(self.steps, self.live)

    def _is_open(self, i: int) -> bool:
        s = self.steps[i]
        if not s.get("text"):
            return False
        return self.picked.get(i, self.live and s["state"] == "run")     # follow the one at work

    def show_steps(self, steps: list[dict], live: bool):
        from .chat_view import AutoBrowser
        from .render import md_to_html

        if self.live and not live:
            self.picked.clear()
        self.steps, self.live = steps, live
        self.setVisible(bool(steps))
        if not steps:
            return
        models = {s["model"] for s in steps if s.get("model")}
        total = sum(s.get("seconds", 0) for s in steps)
        text = f"{len(steps)} steps" if len(steps) != 1 else "1 step"
        if len(models) > 1:
            text = f"{len(models)} models, {text}"
        self.head.setText(f"How this was made: {text}" + (f", {seconds(total)}" if total >= 1 else ""))
        self.head.set_icon("chevron-down" if self.unfolded else "chevron-right", "Show or hide the steps")
        self.head.setVisible(not live)
        self.box.setVisible(live or self.unfolded)
        if not live and not self.unfolded:
            return
        while len(self.rows) < len(steps):
            i = len(self.rows)
            row = StepRow()
            row.clicked.connect(lambda _=False, i=i: self._toggle_row(i))
            body = AutoBrowser(240, theme.document_css(13))
            frame = QFrame()
            fl = QVBoxLayout(frame)
            fl.setContentsMargins(36, 4, 12, 8)
            fl.addWidget(body)
            frame.body, frame.shown = body, None
            self.box_lay.addWidget(row)
            self.box_lay.addWidget(frame)
            self.rows.append((row, frame))
        for i, (row, frame) in enumerate(self.rows):
            here = i < len(steps)
            row.setVisible(here)
            open_ = here and self._is_open(i)
            frame.setVisible(open_)
            if here:
                row.show_step(steps[i], open_)
            if open_ and frame.shown != steps[i]["text"]:
                frame.shown = steps[i]["text"]
                frame.body.setHtml(md_to_html(frame.shown))
                if live and steps[i]["state"] == "run":
                    bar = frame.body.verticalScrollBar()
                    bar.setValue(bar.maximum())


class FileCard(QFrame):
    """The Word file or presentation that was made."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filecard")
        self.path = Path()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 10, 10)
        lay.setSpacing(4)
        self.icon = QLabel()
        lay.addWidget(self.icon)
        lay.addSpacing(10)
        words = QVBoxLayout()
        words.setSpacing(0)
        self.name = ElidedLabel()
        self.name.setObjectName("title")
        self.where = ElidedLabel()
        self.where.setObjectName("tiny")
        words.addWidget(self.name)
        words.addWidget(self.where)
        lay.addLayout(words, 1)
        self.open_btn = IconButton("external-link", "Open it in LibreOffice or your default app", "Open", size=34)
        self.open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path))))
        self.folder_btn = IconButton("folder-open", "Show it in its folder", "Folder", size=34)
        self.folder_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path.parent))))
        lay.addWidget(self.open_btn)
        lay.addWidget(self.folder_btn)
        self.hide()

    def show_file(self, info: dict | None):
        self.setVisible(bool(info))
        if not info:
            return
        self.path = Path(info["path"])
        there = self.path.exists()
        self.icon.setPixmap(icons.pixmap("presentation" if info.get("kind") == "slides" else "file-text",
                                         theme.LINK, 22, 2.0))
        self.name.setText(self.path.name)
        try:
            folder = "~/" + str(self.path.parent.relative_to(Path.home()))
        except ValueError:
            folder = str(self.path.parent)
        self.where.setText(f"Saved in {folder}" if there else "This file was moved or deleted. Use Save as below to make it again.")
        self.open_btn.setVisible(there)
        self.folder_btn.setVisible(there)


class Chip(QFrame):
    """A document or file that goes with the chat, with a button to take it off."""

    removed = Signal()

    def __init__(self, icon: str, name: str, detail: str, tip: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("chip")
        self.setToolTip(tip)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 2, 3, 2)
        lay.setSpacing(7)
        pic = QLabel()
        pic.setPixmap(icons.pixmap(icon, theme.MUTED, 16, 2.0))
        lay.addWidget(pic)
        label = ElidedLabel(name)
        label.setMaximumWidth(210)
        lay.addWidget(label)
        if detail:
            size = QLabel(detail)
            size.setObjectName("tiny")
            lay.addWidget(size)
        x = IconButton("x", f"Remove {name}", size=26, on="SURFACE")
        x.clicked.connect(self.removed)
        lay.addWidget(x)


class DocBar(QWidget):
    """Sits above the message box: the chat's documents, and the usual things to do with them."""

    remove_document = Signal(int)
    remove_file = Signal(int)
    action = Signal(str)            # "summary", "points", "text"
    MOST = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(4)
        self.hide()

    def show_items(self, docs: list, files: list[Path], reading: str = "", quick: bool = True):
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.setVisible(bool(docs or files or reading))
        if docs or files:
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            chips = [("file-text", d.name, f"{len(d.pages)} {d.kind}{'s' if len(d.pages) != 1 else ''}" if d.kind != "text"
                      else f"{d.words:,} words", d.note, self.remove_document, i) for i, d in enumerate(docs)]
            chips += [("paperclip", f.name, "", "Sent with your next message", self.remove_file, i) for i, f in enumerate(files)]
            for icon, name, detail, tip, signal, i in chips[:self.MOST]:
                chip = Chip(icon, name, detail, tip)
                chip.removed.connect(lambda s=signal, i=i: s.emit(i))
                row.addWidget(chip)
            if len(chips) > self.MOST:
                more = QLabel(f"and {len(chips) - self.MOST} more")
                more.setObjectName("tiny")
                more.setToolTip("\n".join(c[1] for c in chips[self.MOST:]))
                row.addWidget(more)
            row.addStretch(1)
            self.lay.addWidget(line)
        if docs and quick:
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(4, 0, 0, 0)
            row.setSpacing(18)
            for icon, text, key, tip in (("book-open", "Summarise", "summary", "Read all of it and write a short summary"),
                                         ("check", "Key points", "points", "List what matters most, with page numbers"),
                                         ("download", "Save its text", "text", "Save the exact words as a .txt file. No model needed.")):
                b = IconButton(icon, tip, text, size=28, flush=True)
                b.clicked.connect(lambda _=False, k=key: self.action.emit(k))
                row.addWidget(b)
            row.addStretch(1)
            self.lay.addWidget(line)
        if reading:
            label = QLabel(reading)
            label.setObjectName("muted")
            self.lay.addWidget(label)

    def sizeHint(self) -> QSize:
        return self.lay.sizeHint()
