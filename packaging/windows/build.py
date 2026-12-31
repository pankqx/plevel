"""Builds Plevel for Windows. Run it on Windows, in the project folder:

    py -m pip install -r requirements.txt pyinstaller
    py packaging/windows/build.py

  dist/Plevel/Plevel.exe               the app
  dist/Plevel-<version>-windows.zip    the same, to give to somebody: unzip and start Plevel.exe
  dist/Plevel-<version>.msix           for the Microsoft Store (needs the Windows SDK; skipped without it)

The .msix is not signed on purpose: the Store does that. Put the three values from Partner Center
into packaging/windows/identity.json before you upload it (see docs/STORE.md).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.dom import minidom
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from plevel import __version__  # noqa: E402

VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=({nums}, 0), prodvers=({nums}, 0), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{who}'), StringStruct('FileDescription', 'Plevel'), StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', 'Plevel'), StringStruct('OriginalFilename', 'Plevel.exe'), StringStruct('ProductName', 'Plevel'),
      StringStruct('ProductVersion', '{v}')])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"""


def manifest(identity: dict) -> str:
    """The Store manifest with the names filled in."""
    text = (HERE / "AppxManifest.xml").read_text(encoding="utf-8")
    for key, value in {**identity, "version": __version__}.items():
        text = text.replace("{" + key + "}", escape(value, {'"': "&quot;"}))
    minidom.parseString(text)
    return text


def sdk_tool(name: str) -> str | None:
    """makeappx.exe and makepri.exe live in the newest Windows SDK."""
    if found := shutil.which(name):
        return found
    kits = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Windows Kits" / "10" / "bin"
    found = sorted(kits.glob(f"10.*/x64/{name}"), key=lambda p: [int(n) for n in p.parts[-3].split(".")])
    return str(found[-1]) if found else None


def main() -> int:
    identity = json.loads((HERE / "identity.json").read_text(encoding="utf-8"))
    build, dist = ROOT / "build", ROOT / "dist"
    build.mkdir(exist_ok=True)
    (build / "version.txt").write_text(VERSION_INFO.format(nums=", ".join(__version__.split(".")), v=__version__,
                                                           who=identity["publisherDisplayName"]), encoding="utf-8")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", str(ROOT / "packaging" / "plevel.spec")], cwd=ROOT, check=True)

    app = dist / "Plevel"
    report = build / "self-test.txt"
    code = subprocess.run([str(app / "Plevel.exe"), "--self-test", str(report)],
                          env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=300).returncode
    print(report.read_text(encoding="utf-8") if report.exists() else "the app did not start")
    if code:
        return code

    # once more with a real window: the self-test runs without one
    picture = dist / "window.png"
    env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
    subprocess.run([str(app / "Plevel.exe"), "--quit-after", "6", "--picture", str(picture)], env=env, timeout=120, check=True)
    if not picture.exists():
        print("The window did not open.")
        return 1

    shutil.make_archive(str(dist / f"Plevel-{__version__}-windows"), "zip", dist, "Plevel")
    makeappx, makepri = sdk_tool("makeappx.exe"), sdk_tool("makepri.exe")
    if not makeappx or not makepri:
        print("No Windows SDK here, so there is no .msix. The zip is ready.")
        return 0
    stage = build / "msix"
    shutil.rmtree(stage, ignore_errors=True)
    shutil.copytree(app, stage / "Plevel")
    shutil.copytree(HERE / "Assets", stage / "Assets")
    (stage / "AppxManifest.xml").write_text(manifest(identity), encoding="utf-8")
    # the index that lets Windows choose between the sizes of each picture
    config = build / "priconfig.xml"
    subprocess.run([makepri, "createconfig", "/cf", str(config), "/dq", "en-US", "/o"], check=True)
    # one index for all sizes: by default it is split into one package per size, which only a .msixbundle can use
    text = config.read_text(encoding="utf-8-sig")
    config.write_text(re.sub(r"<packaging>.*?</packaging>", "", text, flags=re.S), encoding="utf-8")
    subprocess.run([makepri, "new", "/pr", str(stage), "/cf", str(config), "/of", str(stage / "resources.pri"), "/o"], check=True)
    package = dist / f"Plevel-{__version__}.msix"
    packed = subprocess.run([makeappx, "pack", "/d", str(stage), "/p", str(package), "/o"], capture_output=True, text=True, errors="replace")
    if packed.returncode:
        print("\n".join(ln for ln in packed.stdout.splitlines() if "error" in ln.lower()))
        return packed.returncode
    print(f"Ready: {package}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
