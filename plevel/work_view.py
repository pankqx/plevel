"""What you look at while you wait: a line drawing of the work, how far it is, how long it takes."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import motion, theme
from .controls import ElidedLabel
from .progress import Progress, left_text
from .scenes import Scene, Vine

SCENE_OF = {"web": "web", "read": "read", "plan": "plan", "work": "write", "judge": "judge", "file": "file"}


def now_doing(steps: list[dict], text: str, waking: str = "") -> tuple[str, str]:
    """(scene, words) for this moment. `waking` names a model that is still being loaded."""
    step = next((s for s in reversed(steps) if s["state"] == "run"), None)
    if step and step["kind"] in ("web", "file"):
        return SCENE_OF[step["kind"]], step["title"] + (f", {step['note']}" if step.get("note") else "")
    writing = bool(step["text"]) if step else bool(text)
    if waking and not writing:
        return "load", f"Waking {waking.removesuffix(':latest')}"
    if step:
        who = step.get("model", "").removesuffix(":latest")
        title = step["title"]
        if step["kind"] == "work":
            title = f"{'Writing' if writing else 'Thinking about'} “{title.split(': ', 1)[-1]}”" if step.get("section") or \
                title.startswith("Part ") else ("Writing an answer" if writing else "Thinking")
        elif step.get("note"):
            title += f", {step['note']}"
        return (SCENE_OF[step["kind"]] if writing or step["kind"] != "work" else "think",
                f"{title}{f' ({who})' if who and step['kind'] == 'work' else ''}")
    return ("write", "Writing the answer") if text else ("think", "Thinking")


class Percent(QWidget):
    """A big number that rolls instead of jumping."""

    def __init__(self, px: int = 34, parent=None):
        super().__init__(parent)
        self.px = px
        self.setFixedSize(round(px * 2.5), round(px * 1.25))
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.value = motion.Glide(self, 0.0, 420, step=0.4)

    def text(self) -> str:
        return f"{round(self.value.value)}%"

    def paintEvent(self, _):
        p = QPainter(self)
        p.setFont(theme.font(self.px, 700, display=True))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(self.rect()), Qt.AlignRight | Qt.AlignVCenter, self.text())


class WorkView(QWidget):
    """The live panel. It asks `progress` for the number ten times a second, and only while it works."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.progress: Progress | None = None
        self.done_steps = 0
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 4)
        row.setSpacing(20)
        self.scene = Scene(128, 88)
        row.addWidget(self.scene)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addStretch(1)
        top = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(0)
        self.title = ElidedLabel("Thinking")
        self.title.setObjectName("title")
        self.left = QLabel("")
        self.left.setObjectName("muted")
        self.left.setToolTip("An estimate from how fast this model has been on this computer. It gets better with use.")
        words.addWidget(self.title)
        words.addWidget(self.left)
        top.addLayout(words, 1)
        self.percent = Percent()
        self.percent.setToolTip(self.left.toolTip())
        top.addWidget(self.percent)
        col.addLayout(top)
        self.vine = Vine()
        col.addWidget(self.vine)
        col.addStretch(1)
        row.addLayout(col, 1)
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)

    def begin(self, progress: Progress | None):
        self.progress = progress
        self.done_steps = 0
        self.vine.reset()
        self.percent.value.jump(0)
        self.left.setText("")
        self.scene.play("think")
        self._timer.start()

    def show_work(self, steps: list[dict], text: str):
        kind, words = now_doing(steps, text, self.progress.waking() if self.progress else "")
        self.scene.play(kind)
        self.scene.setVisible(not text)             # once the answer is being written, the answer is the show
        self.title.setVisible(not text)
        self.title.setText(words)
        done = sum(s["state"] == "done" for s in steps)
        while self.done_steps < done:
            self.done_steps += 1
            self.vine.leaf()
        self._poll()

    def _poll(self):
        if self.progress is None:
            return
        pct = self.progress.percent()
        self.percent.value.to(pct)
        self.vine.set(pct / 100)
        self.left.setText(left_text(self.progress.seconds_left()))

    def end(self):
        self._timer.stop()
        self.scene.stop()
        self.progress = None

    def hideEvent(self, e):
        super().hideEvent(e)
        self._timer.stop()

    def showEvent(self, e):
        super().showEvent(e)
        if self.progress is not None:
            self._timer.start()
