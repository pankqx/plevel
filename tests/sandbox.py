"""Import this before anything from Plevel. Tests then never touch your settings, your chats or your
Documents folder, and need no screen."""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_place = tempfile.mkdtemp(prefix="plevel-test-")
for name in ("HOME", "USERPROFILE", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "PLEVEL_DOCUMENTS"):
    folder = Path(_place) / name.lower()
    folder.mkdir()
    os.environ[name] = str(folder)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PLEVEL_DEEP_HOST"] = "off"          # the optional second server; only test_deep.py starts one
