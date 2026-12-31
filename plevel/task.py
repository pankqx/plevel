"""Run one slow function off the UI thread:  Task(lambda t: work(t.progress)).start()"""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal


class Task(QThread):
    progressed = Signal(str, float)     # what is happening, share done (below 0 when unknown)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.stopped = False

    def stop(self):
        self.stopped = True

    def progress(self, text: str, share: float | None = None):
        self.progressed.emit(text, -1.0 if share is None else share)

    def run(self):
        try:
            self.done.emit(self.fn(self))
        except Exception as exc:
            self.failed.emit(str(exc) or type(exc).__name__)
