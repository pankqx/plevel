"""Checks that a packaged Plevel has everything it needs:  Plevel --self-test result.txt

Packaging fails quietly: a missing file only shows when somebody uses the feature. This uses each
part once, without a model and without the internet, and writes one line per check."""

from __future__ import annotations

import sqlite3
import tempfile
import traceback
from pathlib import Path


def _checks(tmp: Path):
    def drawing():
        from PySide6.QtGui import QFontDatabase
        from . import icons, theme
        from .mark import tile_pixmap
        assert not tile_pixmap(64).isNull()
        assert {"Hanken Grotesk", "Bricolage Grotesque"} <= set(QFontDatabase.families()), "fonts"
        for f in (theme.ASSETS / "icons").glob("*.svg"):
            assert not icons.pixmap(f.stem, theme.TEXT, 20).isNull(), f.stem

    def documents():
        from . import export
        from .documents import read_document
        for kind, ext in (("word", "docx"), ("slides", "pptx"), ("pdf", "pdf"), ("markdown", "md")):
            f = tmp / f"a.{ext}"
            export.save(kind, "# Solar pumps\n\n## Costs\n\n- The pump is 4500 rupees\n", f)
            assert "4500" in read_document(f).text(), kind

    def answers():
        from .render import highlight_html, md_to_html
        assert "<table" in md_to_html("| a | b |\n|---|---|\n| 1 | 2 |")
        assert "<span" in highlight_html("def f(): return 1", "python", 12)

    def web_parts():
        import pkgutil
        import ddgs.engines as engines
        assert len(list(pkgutil.iter_modules(engines.__path__))) > 3, "search engines"

    def small_scripts():
        from .system import run_python
        f = tmp / "t.py"
        f.write_text("import math, json\nassert math.sqrt(16) == 4\n", encoding="utf-8")
        assert run_python(f, 20) == (True, "ok"), run_python(f, 20)
        f.write_text("assert 1 == 2, 'no'\n", encoding="utf-8")
        assert run_python(f, 20) == (False, "AssertionError: no"), run_python(f, 20)

    def storage():
        from .db import Database
        from .system import data_dir
        db = Database(tmp / "t.db")
        db.add_message(db.create_chat(title="x"), "user", "hello", parent=0)
        db.close()
        assert data_dir().is_dir() and sqlite3.sqlite_version

    def monitor():
        import psutil
        from .monitor import Rates, sample_detail
        assert psutil.virtual_memory().total > 0 and sample_detail(Rates(), 1.0)["cores"]

    return drawing, documents, answers, web_parts, small_scripts, storage, monitor


def run_all(report: str) -> int:
    lines, bad = [], 0
    with tempfile.TemporaryDirectory() as d:
        for check in _checks(Path(d)):
            try:
                check()
                lines.append(f"ok    {check.__name__}")
            except Exception:
                bad += 1
                lines.append(f"FAIL  {check.__name__}\n{traceback.format_exc()}")
    lines.append("ALL OK" if not bad else f"{bad} FAILED")
    Path(report).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if bad else 0
