"""What differs between Linux and Windows, and between running from source and from a package."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
FROZEN = bool(getattr(sys, "frozen", False))        # built with PyInstaller: there is no python to call
SNAP = bool(os.environ.get("SNAP_USER_COMMON")) and os.environ.get("SNAP_NAME", "").startswith("plevel")

START_OLLAMA = ("Start it from the Start menu (Ollama), then press Ctrl+R. It is free at ollama.com." if WINDOWS else
                "Start it with:  sudo systemctl start ollama   and then press Ctrl+R")
GET_OCR = ("Install the free text reader Tesseract from github.com/UB-Mannheim/tesseract/wiki" if WINDOWS else
           "Install the free text reader with: sudo apt install tesseract-ocr")


def home() -> Path:
    """The user's real home. A snap gets a private one as HOME."""
    return Path(os.environ.get("SNAP_REAL_HOME") or Path.home()) if SNAP else Path.home()


def data_dir() -> Path:
    """Where the chats are kept."""
    if WINDOWS:
        folder = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Plevel"
    elif SNAP:                                      # shared by all versions, so an update doesn't copy it
        folder = Path(os.environ["SNAP_USER_COMMON"]) / "plevel"
    else:
        folder = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "plevel"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def documents_dir() -> Path:
    """Where the files that Plevel makes go: Documents/Plevel, or the folder in PLEVEL_DOCUMENTS."""
    from PySide6.QtCore import QStandardPaths
    if os.environ.get("PLEVEL_DOCUMENTS"):
        base = Path(os.environ["PLEVEL_DOCUMENTS"])
    elif SNAP:                                      # inside a snap, Qt answers with the snap's own folder
        base = home() / "Documents"
    else:
        base = Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or home())
    try:
        (base / "Plevel").mkdir(parents=True, exist_ok=True)
    except OSError:
        return home()
    return base / "Plevel"


def settings():
    """What was chosen in the app. On Windows a plain file beside the chats instead of the registry,
    so that deleting one folder removes everything."""
    from PySide6.QtCore import QSettings
    if WINDOWS:
        return QSettings(str(data_dir() / "settings.ini"), QSettings.IniFormat)
    return QSettings("plevel", "plevel")


def run(command: list[str], **kw) -> subprocess.CompletedProcess:
    """subprocess.run that never flashes a console window on Windows."""
    if WINDOWS:
        kw.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
    if kw.get("text"):
        kw.setdefault("encoding", "utf-8")
        kw.setdefault("errors", "replace")
    return subprocess.run(command, capture_output=True, **kw)


def find_program(name: str) -> str | None:
    """Its path, also when a Windows installer didn't add it to PATH."""
    if found := shutil.which(name):
        return found
    if WINDOWS and name == "tesseract":
        for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            for folder in ("Tesseract-OCR", r"Programs\Tesseract-OCR"):
                f = Path(os.environ.get(base, "")) / folder / "tesseract.exe"
                if os.environ.get(base) and f.is_file():
                    return str(f)
    return None


def short_path(folder: Path) -> str:
    """How people write a folder: ~/Documents on Linux, the whole path on Windows."""
    try:
        return str(folder) if WINDOWS else "~/" + str(folder.relative_to(home()))
    except ValueError:
        return str(folder)


# ---- running a small Python file ---------------------------------------------
def run_python(file: Path, timeout: float) -> tuple[bool, str]:
    """Run a script in its own process. (did it end without an error, the last line of the error)"""
    note = file.with_suffix(".result")
    # a packaged Plevel has no python beside it, so it starts itself in a mode that only runs the file
    command = [sys.executable, *(["--check"] if FROZEN else ["-I", __file__]), str(file), str(note)]
    try:
        run(command, timeout=timeout, cwd=file.parent)
    except subprocess.TimeoutExpired:
        return False, "it ran too long"
    except OSError as exc:
        return False, str(exc)
    said = note.read_text(encoding="utf-8") if note.exists() else "it stopped early"
    return said == "ok", said


def check_file(file: str, note: str) -> None:
    """The other side of `run_python`. Writes "ok" or the error, because a windowed program on
    Windows has no output to read."""
    import runpy
    try:
        runpy.run_path(file)
        said = "ok"
    except BaseException as exc:                # also SystemExit: a script may not end the check early
        said = f"{type(exc).__name__}: {exc}".strip(": ")
    Path(note).write_text(said.splitlines()[0][:300], encoding="utf-8")


if __name__ == "__main__":
    check_file(*sys.argv[1:3])
