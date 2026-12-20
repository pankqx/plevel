"""The performance page: what the laptop is doing while the model runs."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

from . import icons, motion, theme
from .controls import mix
from .gauges import AppList, CoreBars, LevelTile, LineGraph, Meter
from .monitor import verdict, vram_pct
from .motion import SmoothScrollArea

PAGE_MAX = 1080


def _rate(bytes_per_s: float | None) -> str:
    if bytes_per_s is None:
        return "Not available"
    if bytes_per_s >= 2**20:
        return f"{bytes_per_s / 2**20:.1f} MB/s"
    return f"{bytes_per_s / 1024:.0f} KB/s"


class Legend(QWidget):
    """Coloured dots with names, for graphs with more than one line."""

    def __init__(self, items: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.items = items
        self.setFixedHeight(20)
        self.setMinimumWidth(170)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(theme.font(13, 500))
        x = float(self.width())
        for name, key in reversed(self.items):
            x -= p.fontMetrics().horizontalAdvance(name)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(x, 0, 200, 20), Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.stat(key)))
            p.drawEllipse(QPointF(x - 11, 10.5), 4.5, 4.5)
            x -= 34


class Facts(QWidget):
    """Plain name-and-value lines."""

    ROW = 34

    def __init__(self, rows: int, parent=None):
        super().__init__(parent)
        self.rows: list[tuple[str, str]] = []
        self.setFixedHeight(self.ROW * rows)

    def set(self, rows: list[tuple[str, str]]):
        if rows != self.rows:
            self.rows = rows
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        for i, (name, value) in enumerate(self.rows):
            r = QRectF(0, i * self.ROW, self.width(), self.ROW)
            p.setFont(theme.font(14))
            p.setPen(QColor(theme.MUTED))
            p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setFont(theme.font(14, 500))
            p.setPen(QColor(theme.TEXT))
            p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, value)


class PerformancePage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = SmoothScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)

        host = QWidget()
        host.setObjectName("canvas")
        row = QHBoxLayout(host)
        row.setContentsMargins(28, 10, 28, 36)
        body = QWidget()
        body.setMaximumWidth(PAGE_MAX)
        body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row.addStretch(1)
        row.addWidget(body, 100)
        row.addStretch(1)
        self.scroll.setWidget(host)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.headline = QLabel("Taking the first reading")
        self.headline.setObjectName("verdict")
        self.headline.setWordWrap(True)
        self.advice = QLabel("")
        self.advice.setObjectName("muted")
        self.advice.setWordWrap(True)
        lay.addWidget(self.headline)
        lay.addSpacing(4)
        lay.addWidget(self.advice)
        lay.addSpacing(22)

        self.tiles = {k: LevelTile(k, n) for k, n in (
            ("cpu", "CPU"), ("gpu", "GPU"), ("ram", "RAM"), ("vram", "VRAM"))}
        self.tile_grid = QGridLayout()
        self.tile_grid.setSpacing(12)
        lay.addLayout(self.tile_grid)
        lay.addSpacing(30)

        self.load_graph = LineGraph()
        self.memory_graph = LineGraph()
        self.speed_graph = LineGraph("tokens per second", window=None, top=None,
                                     empty="Send a message to see how fast the model writes")
        self.cores = CoreBars()
        self.apps = AppList()
        self.facts = Facts(6)
        self.speed_note = QLabel("")
        self.speed_note.setObjectName("muted")
        self.sections = [
            self._section("Load", self.load_graph, Legend([("CPU", "cpu"), ("GPU", "gpu")])),
            self._section("Memory in use", self.memory_graph, Legend([("RAM", "ram"), ("VRAM", "vram")])),
            self._section("Answer speed, tokens per second", self.speed_graph, self.speed_note),
            self._section("CPU threads", self.cores),
            self._section("Apps using the most RAM", self.apps),
            self._section("Disk, network and power", self.facts),
        ]
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(40)
        self.grid.setVerticalSpacing(30)
        lay.addLayout(self.grid)
        lay.addStretch(1)
        self._wide: bool | None = None
        self._arrange(True)

    @staticmethod
    def _section(title: str, widget: QWidget, side: QWidget | None = None) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        head = QHBoxLayout()
        label = QLabel(title)
        label.setObjectName("section")
        head.addWidget(label)
        head.addStretch(1)
        if side:
            head.addWidget(side)
        lay.addLayout(head)
        lay.addWidget(widget)
        lay.addStretch(1)
        return box

    def _arrange(self, wide: bool):
        """Four tiles and two columns when there is room, otherwise two tiles and one column."""
        if wide == self._wide:
            return
        self._wide = wide
        for i, tile in enumerate(self.tiles.values()):
            self.tile_grid.addWidget(tile, 0 if wide else i // 2, i if wide else i % 2)
        for i, section in enumerate(self.sections):
            self.grid.addWidget(section, i // 2 if wide else i, i % 2 if wide else 0)
        for c in range(4):
            self.tile_grid.setColumnStretch(c, 1 if wide or c < 2 else 0)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1 if wide else 0)
        self.grid.setHorizontalSpacing(40 if wide else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._arrange(self.width() >= 820)

    # ---- readings -----------------------------------------------------
    def show_off(self):
        self.headline.setText("Live monitor is off")
        self.advice.setText("Turn on “Live system monitor” in the menu to see readings here.")

    def show_stats(self, st: dict, history):
        headline, advice = verdict(st)
        self.headline.setText(headline)
        self.advice.setText(advice)

        def temp(t):
            return f"{t:.0f}°C" if t is not None else "No temperature sensor"

        cpu_t = st["cpu_temp"]
        self.tiles["cpu"].set(st["cpu_pct"], f"{st['cpu_pct']:.0f}%", temp(cpu_t),
                              "Hot" if (cpu_t or 0) >= 95 else "")
        self.tiles["ram"].set(st["ram_pct"], f"{st['ram_used']:.1f} GB", f"of {st['ram_total']:.0f} GB",
                              "Nearly full" if st["ram_pct"] >= 92 else "")
        g = st.get("gpu")
        if g:
            self.tiles["gpu"].set(g["util"], f"{g['util'] or 0:.0f}%", temp(g["temp"]),
                                  "Hot" if (g["temp"] or 0) >= 87 else "")
            pct = vram_pct(g)
            if pct is not None:
                self.tiles["vram"].set(pct, f"{(g['mem_used'] or 0) / 1024:.1f} GB",
                                       f"of {g['mem_total'] / 1024:.0f} GB", "Full" if pct >= 95 else "")
        else:
            for key in ("gpu", "vram"):
                self.tiles[key].set(0, "None", "No NVIDIA card found")

        s = history.series
        self.load_graph.set_lines([("CPU", "cpu", s["cpu"]), ("GPU", "gpu", s["gpu"])])
        self.memory_graph.set_lines([("RAM", "ram", s["ram"]), ("VRAM", "vram", s["vram"])])
        if "cores" in st:
            self.cores.set(st["cores"])
        if st.get("apps"):
            self.apps.set(st["apps"])
        facts = []
        if "disk_free" in st:
            facts.append(("Free disk space", f"{st['disk_free']:.0f} of {st['disk_total']:.0f} GB"))
        if "cores" in st:
            facts += [("Reading from disk", _rate(st.get("disk_in"))),
                      ("Writing to disk", _rate(st.get("disk_out"))),
                      ("Downloading", _rate(st.get("net_in"))),
                      ("Uploading", _rate(st.get("net_out")))]
        if g and g.get("power") is not None:
            facts.append(("GPU power", f"{g['power']:.0f} W"))
        if facts:
            self.facts.set(facts)

    def show_speed(self, points: list[tuple[float, float]], note: str = ""):
        self.speed_graph.set_lines([("Speed", "", points)])
        self.speed_note.setText(note)


class SidebarMonitor(QAbstractButton):
    """The small always-visible monitor. The whole block opens the performance page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setToolTip("Open the performance page (Ctrl+P)")
        self.setAccessibleName("Open the performance page")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.hover = motion.Glide(self, 0.0, motion.FAST)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(4)
        self.title = QLabel("This laptop")
        self.title.setObjectName("section")
        lay.addWidget(self.title)
        self.meters = {k: Meter(k, n) for k, n in (
            ("cpu", "CPU"), ("gpu", "GPU"), ("ram", "RAM"), ("vram", "VRAM"))}
        for m in self.meters.values():
            lay.addWidget(m)
        lay.addSpacing(4)
        self.model_label = QLabel("")
        self.model_label.setObjectName("tiny")
        self.model_label.setWordWrap(True)
        lay.addWidget(self.model_label)
        for label in (self.title, self.model_label):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)

    def sizeHint(self):
        return self.layout().sizeHint()

    def enterEvent(self, e):
        self.hover.to(1.0)

    def leaveEvent(self, e):
        self.hover.to(0.0)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 1.5) if self.hasFocus() else Qt.NoPen)
        p.setBrush(mix(theme.SURFACE, theme.SURFACE3, 0.7 * self.hover.value))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), theme.R_LG, theme.R_LG)
        icons.paint(p, "chevron-right", self.width() - 28 + 3 * self.hover.value, 11, 16, theme.MUTED)

    def switch_off(self):
        for m in self.meters.values():
            m.hide()
        self.model_label.setText("Live monitor is off")

    def show_stats(self, st: dict):
        g = st.get("gpu")
        with_temp = lambda pct, t: f"{pct:.0f}%" + (f", {t:.0f}°C" if t is not None else "")
        self.meters["cpu"].set(st["cpu_pct"], with_temp(st["cpu_pct"], st["cpu_temp"]),
                               (st["cpu_temp"] or 0) >= 95)
        self.meters["ram"].set(st["ram_pct"], f"{st['ram_used']:.1f} of {st['ram_total']:.0f} GB",
                               st["ram_pct"] >= 92)
        pct = vram_pct(g)
        if g:
            self.meters["gpu"].set(g["util"] or 0, with_temp(g["util"] or 0, g["temp"]), (g["temp"] or 0) >= 87)
        if pct is not None:
            self.meters["vram"].set(
                pct, f"{(g['mem_used'] or 0) / 1024:.1f} of {g['mem_total'] / 1024:.0f} GB", pct >= 95)
        for key, show in (("cpu", True), ("ram", True), ("gpu", bool(g)), ("vram", pct is not None)):
            self.meters[key].setVisible(show)

        lines = []
        for m in st.get("ollama") or []:
            on_gpu = m["gpu_pct"]
            where = ("all on GPU" if on_gpu >= 100 else "all on CPU, slow" if on_gpu == 0
                     else f"{on_gpu}% GPU, {100 - on_gpu}% CPU")
            lines.append(f"{m['name']}: {where}")
        self.model_label.setText("\n".join(lines) or "No model loaded yet")
