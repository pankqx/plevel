"""Runs every test, each in its own process:  python tests/run_all.py"""

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    env = {"QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1", **os.environ}
    bad = []
    for f in sorted(HERE.glob("test_*.py")):
        t = time.time()
        try:
            r = subprocess.run([sys.executable, str(f)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, env=env)
            said, ok = r.stdout + r.stderr, r.returncode == 0 and "ALL OK" in r.stdout
        except subprocess.TimeoutExpired as exc:
            said, ok = f"{(exc.stdout or b'').decode('utf-8', 'replace')}\nno end after 300 s", False
        print(f"{'ok  ' if ok else 'FAIL'}  {f.name}  {time.time() - t:.0f} s", flush=True)
        if not ok:
            bad.append(f.name)
            print("\n".join(said.strip().splitlines()[-40:]), flush=True)
    print("ALL OK" if not bad else f"FAILED: {', '.join(bad)}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
