# -*- coding: utf-8 -*-
"""
core/autonomous_caller.py - Jarvis Mark 60 Cross-Platform Autonomous Call Agent
===============================================================================
Proactive Perception -> Reasoning -> Action loop with Dual-Key Gemini fallback,
safety caps, quiet hours awareness, and explicit 12-hr AM/PM + 24-hr time context.
"""

import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    from core.hardware_profiler import get_hardware_profile
except Exception:
    from hardware_profiler import get_hardware_profile

DOWNLOADS_DIR = Path.home() / "Downloads"
MEMORY_PATH = DOWNLOADS_DIR / "jarvis_autonomous_memory.json"
EVENT_QUEUE_PATH = DOWNLOADS_DIR / "jarvis_smart_call_queue.json"

DEFAULT_MAX_DAILY_CALLS = 18
DEFAULT_MIN_COOLDOWN_S = 12 * 60
BUSY_BACKOFF_S = 90 * 60
MEMORY_MAX_ITEMS = 25


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def get_active_window_title(os_name: str) -> str:
    try:
        import pywinctl as pwc
        win = pwc.getActiveWindow()
        if win and getattr(win, "title", None):
            return str(win.title).strip()[:140]
    except Exception:
        pass

    try:
        if os_name == "windows":
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if hwnd:
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    return buf.value.strip()[:140]
        elif os_name == "macos":
            script = 'tell application "System Events" to get name of first application process whose frontmost is true'
            out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=2)
            return out.strip()[:140]
        elif os_name == "linux":
            out = subprocess.check_output(["xdotool", "getactivewindow", "getwindowname"], text=True, timeout=2)
            return out.strip()[:140]
    except Exception:
        pass
    return "Unknown"


def capture_webcam_jpeg_bytes(max_dim: int = 384) -> bytes | None:
    try:
        import cv2
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            return None
        try:
            for _ in range(2):
                cap.read()
            ok, frame = cap.read()
            if not ok or frame is None:
                return None
            h, w = frame.shape[:2]
            scale = min(1.0, float(max_dim) / max(h, w))
            if scale < 1.0:
                frame = cv2.resize(frame, (int(w * scale), int(h * scale)))
            ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
            return bytes(buf) if ok_enc else None
        finally:
            cap.release()
    except Exception:
        return None


def _load_memory() -> dict[str, Any]:
    today = datetime.now().strftime("%Y-%m-%d")
    mem = _read_json(MEMORY_PATH, {})
    if not isinstance(mem, dict) or mem.get("date") != today:
        mem = {
            "date": today,
            "calls_today": 0,
            "last_call_ts": 0.0,
            "busy_until_ts": 0.0,
            "next_allowed_eval_ts": 0.0,
            "study_focus_active": False,
            "last_window": "",
            "window_since_ts": time.time(),
            "events": [],
        }
    return mem


def add_memory_note(note: str, source: str = "system") -> None:
    mem = _load_memory()
    events = mem.get("events") or []
    events.append({
        "ts": datetime.now().strftime("%I:%M %p"),
        "source": source,
        "note": " ".join(str(note).split()).strip()[:200],
    })
    mem["events"] = events[-MEMORY_MAX_ITEMS:]
    _write_json(MEMORY_PATH, mem)


def set_study_focus(active: bool) -> None:
    mem = _load_memory()
    mem["study_focus_active"] = bool(active)
    _write_json(MEMORY_PATH, mem)
    add_memory_note(f"Study Focus Mode turned {'ON' if active else 'OFF'}", source="user")


def mark_user_busy(minutes: int = 90) -> None:
    mem = _load_memory()
    mem["busy_until_ts"] = max(float(mem.get("busy_until_ts") or 0.0), time.time() + minutes * 60)
    _write_json(MEMORY_PATH, mem)
    add_memory_note(f"User busy/cut call; pausing autonomous calls for {minutes}m", source="governance")


def queue_external_event(topic: str, context: str, priority: str = "normal") -> bool:
    q = _read_json(EVENT_QUEUE_PATH, [])
    if not isinstance(q, list):
        q = []
    q.append({
        "topic": str(topic).strip()[:48],
        "context": " ".join(str(context).split()).strip()[:280],
        "priority": str(priority).lower(),
        "queued_at": time.time(),
    })
    _write_json(EVENT_QUEUE_PATH, q[-15:])
    return True


def _ask_autonomous_brain(
    perception: dict[str, Any],
    mem: dict[str, Any],
    cur_cfg: dict[str, Any],
    webcam_jpg: bytes | None = None,
) -> dict[str, Any]:
    keys = [
        str(cur_cfg.get("gemini_api_key_1") or os.environ.get("GEMINI_API_KEY_1") or "").strip(),
        str(cur_cfg.get("gemini_api_key_2") or os.environ.get("GEMINI_API_KEY_2") or "").strip(),
    ]
    keys = [k for k in keys if k]
    if not keys:
        return {"action": "WAIT", "next_check_min": 5, "greeting": "", "memory_note": ""}

    recent_mem = "\n".join(
        f"- [{e.get('ts')}] ({e.get('source')}): {e.get('note')}"
        for e in (mem.get("events") or [])[-8:]
    ) or "None"

    prompt = (
        "You are JARVIS Mark 60's Autonomous Proactive Call Brain for Maheshwar sir.\n"
        "You have full autonomy to decide whether to call him RIGHT NOW on Telegram.\n"
        "Rules:\n"
        "- If Study Focus is ON and webcam/screen shows phone distraction, YouTube/Reels, or sleeping -> CALL_NOW with a friendly, motivating Hinglish nudge.\n"
        "- If there is an urgent queued event or critical battery (<15% unplugged) -> CALL_NOW.\n"
        "- If memory shows he recently asked for a break or is focused on studying/coding -> WAIT.\n"
        "- Never be annoying. Only call when it genuinely helps him.\n\n"
        f"Live Perception: {json.dumps(perception, ensure_ascii=False)}\n"
        f"Calls made today: {mem.get('calls_today', 0)}\n"
        f"Recent Memory:\n{recent_mem}\n\n"
        'Return ONLY valid JSON: {"action": "CALL_NOW" | "WAIT", "next_check_min": <int 2-30>, '
        '"greeting": "<1-2 short natural Hinglish sentences if CALL_NOW>", '
        '"memory_note": "<short 1-line observation to remember>"}'
    )

    try:
        from google import genai
        from google.genai import types

        contents: Any = [prompt]
        if webcam_jpg:
            contents.append(types.Part.from_bytes(data=webcam_jpg, mime_type="image/jpeg"))

        for k in keys:
            try:
                client = genai.Client(api_key=k)
                resp = client.models.generate_content(model="gemini-2.5-flash", contents=contents)
                raw = (getattr(resp, "text", None) or "").strip()
                if "{" in raw and "}" in raw:
                    parsed = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
                    return {
                        "action": str(parsed.get("action") or "WAIT").upper(),
                        "next_check_min": max(2, min(45, int(parsed.get("next_check_min") or 5))),
                        "greeting": str(parsed.get("greeting") or "").strip(),
                        "memory_note": str(parsed.get("memory_note") or "").strip(),
                    }
            except Exception:
                continue
    except Exception:
        pass

    return {"action": "WAIT", "next_check_min": 5, "greeting": "", "memory_note": ""}


def autonomous_step(cur_cfg: dict[str, Any]) -> dict[str, Any] | None:
    now = time.time()
    prof = get_hardware_profile()
    mem = _load_memory()

    if now < float(mem.get("next_allowed_eval_ts") or 0.0):
        return None

    max_calls = int(cur_cfg.get("autonomous_daily_cap") or DEFAULT_MAX_DAILY_CALLS)
    if int(mem.get("calls_today") or 0) >= max_calls:
        return None

    if now < float(mem.get("busy_until_ts") or 0.0):
        return None
    if (now - float(mem.get("last_call_ts") or 0.0)) < DEFAULT_MIN_COOLDOWN_S:
        return None

    active_win = get_active_window_title(prof.os_name)
    if active_win != mem.get("last_window"):
        mem["last_window"] = active_win
        mem["window_since_ts"] = now
    win_duration_min = round((now - float(mem.get("window_since_ts") or now)) / 60.0, 1)

    bat_pct, plugged = None, None
    try:
        import psutil
        bat = psutil.sensors_battery()
        if bat is not None:
            bat_pct = int(bat.percent)
            plugged = bool(bat.power_plugged)
    except Exception:
        pass

    q = _read_json(EVENT_QUEUE_PATH, [])
    queued_events = [e for e in (q if isinstance(q, list) else []) if (now - float(e.get("queued_at") or now)) < 14400]
    if queued_events:
        _write_json(EVENT_QUEUE_PATH, [])

    study_on = bool(mem.get("study_focus_active") or cur_cfg.get("study_focus_active", False))
    is_critical_bat = (bat_pct is not None and (not plugged) and bat_pct <= 15)

    if not (study_on or queued_events or is_critical_bat):
        mem["next_allowed_eval_ts"] = now + prof.vision_interval_s
        _write_json(MEMORY_PATH, mem)
        return None

    webcam_jpg = None
    if study_on and bool(cur_cfg.get("autonomous_webcam_vision", True)):
        webcam_jpg = capture_webcam_jpeg_bytes(max_dim=prof.vision_max_dim)

    now_dt = datetime.now()
    perception = {
        "time_12h": now_dt.strftime("%I:%M %p, %A"),
        "time_24h": now_dt.strftime("%H:%M"),
        "hardware_tier": f"{prof.tier} ({prof.os_name})",
        "active_window": active_win,
        "active_window_minutes": win_duration_min,
        "study_focus_mode": study_on,
        "webcam_attached": webcam_jpg is not None,
        "battery_pct": bat_pct,
        "charger_plugged": plugged,
        "queued_events": queued_events,
    }

    decision = _ask_autonomous_brain(perception, mem, cur_cfg, webcam_jpg=webcam_jpg)
    mem["next_allowed_eval_ts"] = now + (decision.get("next_check_min", 5) * 60.0)

    if decision.get("memory_note"):
        events = mem.get("events") or []
        events.append({
            "ts": now_dt.strftime("%I:%M %p"),
            "source": "ai_observer",
            "note": decision["memory_note"][:200],
        })
        mem["events"] = events[-MEMORY_MAX_ITEMS:]

    if decision.get("action") == "CALL_NOW" and decision.get("greeting"):
        mem["calls_today"] = int(mem.get("calls_today") or 0) + 1
        mem["last_call_ts"] = now
        _write_json(MEMORY_PATH, mem)
        return {
            "mode": "call",
            "greeting": decision["greeting"][:220],
            "reason": "autonomous_ai",
        }

    _write_json(MEMORY_PATH, mem)
    return None
