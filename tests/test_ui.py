"""Look and feel:  QT_QPA_PLATFORM=offscreen python tests/test_ui.py

Themes, animation helper, command palette search, the performance page and shortcuts.
"""

import os
import tempfile
import time
from pathlib import Path

import sandbox  # noqa: E402,F401  (first: it points everything at throwaway folders)
import fake_ollama  # noqa: E402

server, port = fake_ollama.start(delay=0.03)
os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{port}"

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from plevel import motion, theme  # noqa: E402
from plevel.db import Database  # noqa: E402
from plevel.main_window import MainWindow  # noqa: E402
from plevel.monitor import History, Rates, verdict  # noqa: E402
from plevel.palette import Command, search  # noqa: E402


def wait(app, cond, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def contrast(a: str, b: str) -> float:
    def lum(c):
        parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in QColor(c).getRgbF()[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def check_themes():
    assert set(theme.PALETTES["light"]) == set(theme.PALETTES["dark"]), "both themes need every colour"
    for name in ("light", "dark"):
        assert theme.apply(name) == name and theme.ACCENT in theme.stylesheet()
        for ink, paper in (("TEXT", "BG"), ("TEXT", "SURFACE"), ("MUTED", "BG"), ("MUTED", "SURFACE"),
                           ("ON_ACCENT", "ACCENT"), ("ON_ACCENT", "ACCENT_HOVER"), ("LINK", "BG"), ("DANGER", "DANGER_SOFT"),
                           ("SYN_COMMENT", "CODE_BG"), ("SYN_NUMBER", "CODE_BG"), ("TEXT", "ACCENT_SOFT")):
            c = contrast(getattr(theme, ink), getattr(theme, paper))
            assert c >= 4.5, f"{name}: {ink} on {paper} is only {c:.2f}"
        for card in theme.INKS[name]:
            fill, line = theme.ink(card)
            for ink in ("TEXT", "MUTED", "LINK", "DANGER"):
                c = contrast(getattr(theme, ink), fill)
                assert c >= 4.5, f"{name}: {ink} on a {card} card is only {c:.2f}"
            assert contrast(line, theme.BG) >= 3, f"{name}: a {card} line is hard to see"
        for key, ink in theme.ON_STAT.items():
            c = contrast(ink, theme.stat(key))
            assert c >= 4, f"{name}: text on {key} is only {c:.2f}"
    assert theme.apply("nonsense") in ("light", "dark") and theme.MODE == "system"


def check_numbers():
    h = History()
    base = {"cpu_pct": 10, "ram_pct": 50, "gpu": {"util": None, "mem_used": 1024, "mem_total": 4096}}
    h.add(base, now=1.0)
    assert h.series["vram"][0] == (1.0, 25.0) and not h.series["gpu"], "an unknown reading is not a zero"
    r = Rates()
    assert r.rate("x", 1000, 1.0) == 0 and r.rate("x", 3000, 2.0) == 2000
    assert r.rate("x", 10, 3.0) == 0, "a counter that restarted must not go negative"
    st = {"ram_pct": 50, "cpu_temp": None, "gpu": None, "ollama": []}
    assert verdict(st)[0] == "Ready when you are"
    st["ollama"] = [{"name": "m", "gpu_pct": 60}]
    assert "60% of m" in verdict(st)[1]
    st.update(ram_pct=95, apps=[{"name": "ollama", "mem": 5}, {"name": "firefox", "mem": 3}])
    assert "firefox" in verdict(st)[1], "never suggest closing Ollama itself"


def check_search():
    cmds = [Command(t, lambda: None) for t in ("New chat", "Export chat as Markdown", "qwen2.5-coder:7b")]
    cmds.append(Command("Performance", lambda: None, words="cpu gpu"))
    titles = lambda q: [c.title for c in search(q, cmds)]
    assert titles("")[0] == "New chat" and len(titles("")) == 4
    assert titles("coder")[0] == "qwen2.5-coder:7b"
    assert titles("ecm")[0] == "Export chat as Markdown", "first letters of words"
    assert titles("gpu")[0] == "Performance" and titles("zzzz") == []


def check_motion(app):
    w = QWidget()
    g = motion.Glide(w, 0.0)
    g.to(50)
    assert g.value == 50 and not g.running(), "hidden widgets must not animate"
    w.show()
    g.to(80)
    assert g.running() and wait(app, lambda: g.value == 80)
    motion.set_reduced(True)
    g.to(10)
    assert g.value == 10 and not g.running()
    motion.set_reduced(False)


def main():
    app = QApplication([])
    theme.load_fonts()
    check_themes()
    check_numbers()
    check_search()
    check_motion(app)

    theme.install(app, "light")
    win = MainWindow(Database(Path(tempfile.mkdtemp()) / "t.db"))
    win.show()
    assert wait(app, lambda: win.model_combo.count() == 2 and win.last_stats)

    # performance page, opened mid-answer: live speed, detailed readings, back with Esc
    win.input.setPlainText("hello")
    win.send()
    assert wait(app, lambda: win.token_count > 2)
    QTest.keyClick(win, Qt.Key_P, Qt.ControlModifier)
    assert win.pages.currentWidget() is win.perf and win.title_label.text() == "Performance"
    assert wait(app, lambda: win.perf.cores.values() and win.perf.apps.apps), "detailed readings"
    assert wait(app, lambda: len(win.messages) == 2 and not win.worker.isRunning())
    assert win.speed and win.perf.speed_graph.lines, "speed graph should have points"
    assert not win._speed_timer.isActive(), "nothing may keep ticking after the answer"
    QTest.keyClick(win, Qt.Key_Escape)
    assert win.pages.currentWidget() is win.chat_page and win.monitor.interval_ms == 2000

    # theme switch keeps the conversation and is remembered
    blocks = win.chat.code_blocks()
    win.set_theme("dark")
    assert theme.NAME == "dark" and win.chat.code_blocks() == blocks and blocks
    assert win.qs.value("theme") == "dark"

    # settings slide in and out
    QTest.keyClick(win, Qt.Key_Comma, Qt.ControlModifier)
    assert wait(app, lambda: win.settings_panel.x() == win.centralWidget().width() - win.DRAWER)
    QTest.keyClick(win, Qt.Key_Escape)
    assert wait(app, lambda: not win.settings_panel.isVisible())

    # Ctrl+K, type, Enter
    QTest.keyClick(win, Qt.Key_K, Qt.ControlModifier)
    assert win.palette_.isVisible()
    QTest.keyClicks(win.palette_.edit, "light theme")
    QTest.keyClick(win.palette_.edit, Qt.Key_Return)
    assert theme.NAME == "light" and not win.palette_.isVisible()

    # an animation that outlives its window would crash here
    win.set_theme("dark")
    win.close()
    wait(app, lambda: False, 0.5)
    server.shutdown()
    print("ALL OK")


if __name__ == "__main__":
    main()
