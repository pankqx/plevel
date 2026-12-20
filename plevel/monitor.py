"""Live system stats: RAM, CPU, NVIDIA GPU (via nvidia-smi), temperatures, and where
Ollama has put the loaded model (GPU vs CPU). Sampled on a background thread.

`SystemMonitor.detailed` adds per-core load, disk, network and the apps using the most
memory. That costs a little more, so it is on only while the performance page is open.
"""

from __future__ import annotations

import subprocess
import time
from collections import deque

import psutil
from PySide6.QtCore import QThread, Signal

from .ollama_client import DEFAULT_HOST, make_client

GPU_QUERY = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"


def _num(s: str) -> float | None:
    s = s.strip()
    try:
        return float(s)
    except ValueError:
        return None  # "[N/A]", "[Not Supported]", ""


def parse_nvidia_smi(text: str) -> list[dict]:
    """Parse `nvidia-smi --query-gpu=... --format=csv,noheader,nounits` output."""
    gpus = []
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        gpus.append({
            "name": parts[0],
            "util": _num(parts[1]),
            "mem_used": _num(parts[2]),    # MiB
            "mem_total": _num(parts[3]),   # MiB
            "temp": _num(parts[4]),        # deg C
            "power": _num(parts[5]) if len(parts) > 5 else None,
        })
    return gpus


def sample_gpu() -> dict | None:
    """First NVIDIA GPU, or None if nvidia-smi is missing or fails."""
    try:
        out = subprocess.run(
            ["nvidia-smi", f"--query-gpu={GPU_QUERY}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    gpus = parse_nvidia_smi(out.stdout)
    return gpus[0] if gpus else None


def cpu_temperature() -> float | None:
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None
    if not temps:
        return None
    for key in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
        entries = temps.get(key)
        if not entries:
            continue
        # prefer the package sensor, else the hottest core
        for e in entries:
            if "package" in (e.label or "").lower():
                return e.current
        return max(e.current for e in entries)
    return None


def sample_ollama(host: str) -> list[dict]:
    """Models currently loaded in Ollama, with how much sits in GPU memory."""
    try:
        resp = make_client(host).ps()
    except Exception:
        return []
    models = resp["models"] if isinstance(resp, dict) else resp.models
    out = []
    for m in models:
        get = (lambda k, d=None: m.get(k, d)) if isinstance(m, dict) else (lambda k, d=None: getattr(m, k, d))
        size = get("size", 0) or 0
        vram = get("size_vram", 0) or 0
        out.append({
            "name": get("model") or get("name") or "?",
            "size": size,
            "size_vram": vram,
            "gpu_pct": round(100 * vram / size) if size else 0,
        })
    return out


def top_memory_apps(limit: int = 6) -> list[dict]:
    """Apps using the most memory, with all processes of one app added together.

    Uses resident memory, so pages shared between processes are counted more than once:
    good for "what is big?", not for exact totals."""
    totals: dict[str, list] = {}
    for proc in psutil.process_iter(["name", "memory_info"]):
        mem, name = proc.info["memory_info"], proc.info["name"]
        if not mem or not name:
            continue
        entry = totals.setdefault(name, [0, 0])
        entry[0] += mem.rss
        entry[1] += 1
    rows = [{"name": n, "mem": m / 2**30, "count": c} for n, (m, c) in totals.items()]
    return sorted(rows, key=lambda r: -r["mem"])[:limit]


class Rates:
    """Turns ever-growing byte counters into bytes per second."""

    def __init__(self):
        self._last: dict[str, tuple[float, float]] = {}

    def rate(self, key: str, total: float, now: float) -> float:
        before = self._last.get(key)
        self._last[key] = (now, total)
        if not before or now <= before[0] or total < before[1]:
            return 0.0
        return (total - before[1]) / (now - before[0])


def sample_detail(rates: Rates, now: float) -> dict:
    """Per-core load, disk space and traffic, network traffic."""
    out: dict = {"cores": psutil.cpu_percent(interval=None, percpu=True)}
    try:
        du = psutil.disk_usage("/")
        out["disk_free"], out["disk_total"] = du.free / 2**30, du.total / 2**30
    except OSError:
        pass
    for prefix, read, fields in (
            ("disk", psutil.disk_io_counters, ("read_bytes", "write_bytes")),
            ("net", psutil.net_io_counters, ("bytes_recv", "bytes_sent"))):
        try:
            counters = read()
        except (OSError, RuntimeError):
            counters = None
        for field, label in zip(fields, ("in", "out")):
            if counters:
                out[f"{prefix}_{label}"] = rates.rate(field, getattr(counters, field), now)
    return out


class History:
    """The last couple of minutes of each stat, as (time, value) points."""

    def __init__(self, keys=("cpu", "gpu", "ram", "vram"), points: int = 180):
        self.series = {k: deque(maxlen=points) for k in keys}

    def add(self, st: dict, now: float | None = None) -> None:
        now = time.time() if now is None else now
        values = {"cpu": st["cpu_pct"], "ram": st["ram_pct"]}
        g = st.get("gpu")
        if g:
            values["gpu"] = g["util"]
            values["vram"] = vram_pct(g)
        for key, v in values.items():
            if v is not None:
                self.series[key].append((now, float(v)))


def vram_pct(g: dict | None) -> float | None:
    if not g or not g.get("mem_total"):
        return None
    return 100 * (g["mem_used"] or 0) / g["mem_total"]


def verdict(st: dict) -> tuple[str, str]:
    """One plain sentence on how the laptop is doing, and one on what to do about it."""
    g = st.get("gpu") or {}
    models = st.get("ollama") or []
    if st["ram_pct"] >= 92:
        apps = [a for a in st.get("apps") or [] if "ollama" not in a["name"] and "llama" not in a["name"]]
        tip = f"Closing {apps[0]['name']} would free up to {apps[0]['mem']:.1f} GB. " if apps else ""
        return "RAM is nearly full", tip + "Answers slow down a lot once Ubuntu starts using the disk as memory."
    if (st.get("cpu_temp") or 0) >= 95 or (g.get("temp") or 0) >= 87:
        return "Running hot", "The laptop slows itself down at this temperature. Raise the back or give it a minute."
    if not models:
        return "Ready when you are", "No model is loaded yet. It loads with your first message."
    m = models[0]
    if m["gpu_pct"] >= 100:
        return "Running at full speed", f"{m['name']} fits completely on the GPU."
    if m["gpu_pct"] == 0:
        return "Running on the CPU", f"{m['name']} isn't using the GPU, so answers are slow."
    return "Too big for the GPU", (
        f"Only {m['gpu_pct']}% of {m['name']} fits; the rest runs on the CPU and is slower. "
        "A smaller model or a shorter context length helps.")


def sample(host: str, use_gpu: bool = True) -> dict:
    vm = psutil.virtual_memory()
    return {
        "ram_used": (vm.total - vm.available) / 2**30,   # GiB
        "ram_total": vm.total / 2**30,
        "ram_pct": vm.percent,
        "cpu_pct": psutil.cpu_percent(interval=None),
        "cpu_temp": cpu_temperature(),
        "gpu": sample_gpu() if use_gpu else None,
        "ollama": sample_ollama(host),
    }


class SystemMonitor(QThread):
    stats = Signal(dict)

    def __init__(self, host: str = DEFAULT_HOST, interval: float = 2.0):
        super().__init__()
        self.host = host
        self.interval_ms = int(interval * 1000)
        self.detailed = False
        self._stop = False

    def set_detailed(self, on: bool):
        """The performance page is open: sample every second, with the extra readings."""
        self.detailed = on
        self.interval_ms = 1000 if on else 2000

    def stop(self):
        self._stop = True

    def run(self):
        psutil.cpu_percent(interval=None)  # prime the counter
        psutil.cpu_percent(interval=None, percpu=True)
        have_gpu = True
        rates, apps, apps_at = Rates(), [], 0.0
        while not self._stop:
            try:
                s = sample(self.host, have_gpu)
                if have_gpu and s["gpu"] is None:
                    have_gpu = False  # no nvidia-smi: stop spawning it every tick
                if self.detailed:
                    now = time.monotonic()
                    s.update(sample_detail(rates, now))
                    if now - apps_at >= 4:      # walking every process is the costly part
                        apps, apps_at = top_memory_apps(), now
                    s["apps"] = apps
                self.stats.emit(s)
            except Exception:
                pass
            waited = 0
            while waited < self.interval_ms and not self._stop:
                self.msleep(100)
                waited += 100
