"""
core/trace_log.py - silent run trace for plugins (Mark 60).

Records which plugin ran, how long it took and whether it crashed, so slow or
flaky tools can be found with real numbers. It never asks anything, never
blocks a plugin and never raises: a failure here is swallowed.

Data lives in <user data dir>/traces/plugin_runs.jsonl (rotated at ~2 MB).
"""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from pathlib import Path

_LOCK = threading.Lock()
_MAX_BYTES = 2_000_000


def _path() -> Path:
    from core.user_paths import get_user_data_dir
    d = get_user_data_dir() / "traces"
    d.mkdir(parents=True, exist_ok=True)
    return d / "plugin_runs.jsonl"


def record(name: str, duration_ms: float, ok: bool, error: str = "") -> None:
    """Append one run. Safe to call from any thread."""
    try:
        row = {"t": round(time.time(), 3), "name": str(name),
               "ms": round(float(duration_ms), 1), "ok": bool(ok)}
        if error:
            row["err"] = str(error)[:200]
        p = _path()
        with _LOCK:
            if p.exists() and p.stat().st_size > _MAX_BYTES:
                p.replace(p.with_suffix(".jsonl.1"))
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _rows(hours: float):
    cutoff = time.time() - hours * 3600
    out = []
    try:
        p = _path()
        with _LOCK:
            lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
        for ln in lines:
            try:
                r = json.loads(ln)
                if r.get("t", 0) >= cutoff:
                    out.append(r)
            except Exception:
                continue
    except Exception:
        pass
    return out


def summary(hours: float = 24.0, top: int = 5) -> dict:
    """Aggregate runs of the last `hours` hours per plugin."""
    agg = defaultdict(lambda: {"runs": 0, "fails": 0, "ms": 0.0, "max_ms": 0.0})
    for r in _rows(hours):
        a = agg[r["name"]]
        a["runs"] += 1
        a["fails"] += 0 if r.get("ok", True) else 1
        a["ms"] += r.get("ms", 0.0)
        a["max_ms"] = max(a["max_ms"], r.get("ms", 0.0))
    table = [{"name": n, "runs": a["runs"], "fails": a["fails"],
              "avg_ms": round(a["ms"] / a["runs"], 1), "max_ms": round(a["max_ms"], 1)}
             for n, a in agg.items()]
    return {
        "hours": hours,
        "total_runs": sum(t["runs"] for t in table),
        "most_used": sorted(table, key=lambda t: -t["runs"])[:top],
        "slowest": sorted(table, key=lambda t: -t["avg_ms"])[:top],
        "failing": sorted([t for t in table if t["fails"]], key=lambda t: -t["fails"])[:top],
    }
