"""Work off the UI thread:  Task(lambda t: work(t.progress)).start()"""

from __future__ import annotations

import time

from PySide6.QtCore import QThread, Signal

_alive: set["Thread"] = set()


class Thread(QThread):
    """A QThread that is safe to forget. Qt ends the whole program when a thread object is thrown away
    while its thread is still on its last instructions, so everything started is held here until it is over."""

    def start(self, *args):
        for t in [t for t in _alive if t.isFinished()]:
            _alive.discard(t)
        _alive.add(self)
        super().start(*args)


def wait_for_all(ms: int = 3000) -> None:
    """Before the program ends."""
    end = time.monotonic() + ms / 1000
    for t in list(_alive):
        if t.isRunning():
            t.wait(max(1, round((end - time.monotonic()) * 1000)))


class Task(Thread):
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
