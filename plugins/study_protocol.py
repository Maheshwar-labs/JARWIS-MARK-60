"""
plugins/study_protocol.py — JARVIS & FRIDAY Study Protocol v5.1 FULL HYPERION (Autonomous)

- Zero-Spam AI Semantic Classifier: Understands YouTube lectures vs entertainment using API fallback chain + cache.
- 100% Silent Headless Webcam: MediaPipe Tasks API (FaceLandmarker) Iris-Gaze + EAR/PERCLOS + MAR + 3D Head Pose.
- Autonomous Intervention: Voice reminders + optional auto_minimize on repeat hard distractions (Instagram/Games).
- Modes: study_session (15-min webcam burst + 5s screen watch) & pomodoro (25m focus / 5m break + 20-30m webcam burst).
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from core.semantic_study_judge import judge_window
from core.study_telemetry import (
    get_active_window_title,
    minimize_foreground_window,
    silent_webcam_burst_scan,
)

PLUGIN = {
    "level": "basic",
    "label": "Study Protocol v5.1 FULL HYPERION",
    "summary": "Autonomous AI Study Agent: Zero-spam YouTube semantic classifier + MediaPipe Tasks Iris-Gaze/EAR webcam + Pomodoro.",
    "name": "study_protocol",
    "description": (
        "Starts, stops, or checks the autonomous Study Protocol v5.1 FULL HYPERION. "
        "Uses AI semantic classification to allow YouTube lectures with zero spam while catching Instagram, "
        "Shorts, and entertainment. Runs 100% silently in the background (no popup window) with 15-min webcam "
        "bursts in 'study_session' mode and 20-30 min bursts in 'pomodoro' mode. "
        "Actions: start, stop, status, check_now, report."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "start, stop, status, check_now, or report"},
            "mode": {"type": "STRING", "description": "study_session (15 min) or pomodoro (25 min)"},
            "interval_minutes": {"type": "INTEGER", "description": "Optional webcam check interval in minutes"},
            "subject": {"type": "STRING", "description": "Subject e.g. Physics, Chemistry, Maths, Coding"},
            "auto_minimize": {"type": "BOOLEAN", "description": "If true, autonomously minimizes repeat distracting apps like Instagram/Games"},
        },
        "required": ["action"],
    },
}

TOOL = PLUGIN
LOG_FILE = Path("memory/study_protocol_log.json")

_LOCK = threading.Lock()
_STOP = threading.Event()
_THREAD: threading.Thread | None = None
_PLAYER: Any = None

_STATE: dict[str, Any] = {
    "active": False, "mode": "study_session", "subject": "General",
    "interval_s": 900, "auto_minimize": False, "started_at": 0.0,
    "checks": 0, "focused_checks": 0, "away_checks": 0, "drowsy_checks": 0,
    "yawn_checks": 0, "distractions": 0, "focus_score": 100,
    "last_window": "", "last_verdict": "NEUTRAL", "last_cam": "n/a",
    "last_alert_ts": 0.0, "distract_since": 0.0, "alert_tier": 0,
    "pomodoro_phase": "focus", "phase_start": 0.0, "blocks_done": 0,
}


def _notify(msg: str) -> None:
    pl = _PLAYER
    if pl is not None:
        for fn_name in ("plugin_say", "speak"):
            fn = getattr(pl, fn_name, None)
            if callable(fn):
                try:
                    fn(msg)
                    return
                except Exception:
                    pass


def _save_report() -> None:
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        hist = json.loads(LOG_FILE.read_text(encoding="utf-8")) if LOG_FILE.exists() else []
        mins = round((time.monotonic() - _STATE["started_at"]) / 60.0, 1) if _STATE["started_at"] else 0.0
        hist.append({
            "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "mode": _STATE["mode"], "subject": _STATE["subject"],
            "duration_min": mins, "focus_score": _STATE["focus_score"],
            "checks": _STATE["checks"], "distractions": _STATE["distractions"],
            "away": _STATE["away_checks"], "drowsy": _STATE["drowsy_checks"],
            "yawn": _STATE["yawn_checks"], "blocks_done": _STATE["blocks_done"],
        })
        LOG_FILE.write_text(json.dumps(hist[-50:], indent=2), encoding="utf-8")
    except Exception:
        pass


def _run_focus_check(announce: bool = True) -> str:
    win = get_active_window_title()
    verdict, src = judge_window(win, subject=_STATE["subject"])
    cam = silent_webcam_burst_scan(burst_frames=7)
    st = cam["status"]

    with _LOCK:
        _STATE["checks"] += 1
        _STATE["last_window"] = win
        _STATE["last_verdict"] = f"{verdict}({src})"
        _STATE["last_cam"] = st
        if "away" in st: _STATE["away_checks"] += 1
        elif "drowsy" in st: _STATE["drowsy_checks"] += 1
        elif "yawn" in st: _STATE["yawn_checks"] += 1
        elif cam["score"] >= 85: _STATE["focused_checks"] += 1

        win_pen = 30 if verdict in ("INSTANT_DISTRACT", "DISTRACTION") else 0
        raw_score = max(0, min(100, cam["score"] - win_pen))
        _STATE["focus_score"] = int((_STATE["focus_score"] * 0.55) + (raw_score * 0.45))

    if announce:
        if "away" in st:
            _notify("Study check: aap desk par nahi ho, wapas study par aao.")
        elif "drowsy" in st:
            _notify("Neend aa rahi hai — 2 minute paani pee kar face wash kar lo, phir padho.")
        elif "yawn" in st:
            _notify("Thakaan lag rahi hai — ek chhota stretch le lo aur focus reset karo.")
        elif st == "looking_down_phone":
            _notify("Phone neeche rakho, wapas screen aur padhai par focus karo.")
        elif st == "gaze_off_screen":
            _notify("Focus alert: aankhein screen se hat rahi hain, wapas topic par aao.")
        elif verdict in ("INSTANT_DISTRACT", "DISTRACTION"):
            _notify(f"Distraction alert: {win[:40]} band karo aur {_STATE['subject']} par focus karo.")

    return (
        f"Score={_STATE['focus_score']}% | engine={cam['engine']} | cam={st} "
        f"(EAR={cam['ear']}, PERCLOS={cam['perclos']}%, MAR={cam['mar']}, Gaze={cam['gaze']}, "
        f"Yaw={cam['yaw']}, Pitch={cam['pitch']}) | screen={verdict}({src})"
    )


def _background_loop() -> None:
    last_cam = time.monotonic()
    while not _STOP.is_set():
        now = time.monotonic()
        mode = _STATE["mode"]
        win = get_active_window_title()
        verdict, src = judge_window(win, subject=_STATE["subject"])

        with _LOCK:
            _STATE["last_window"] = win
            _STATE["last_verdict"] = f"{verdict}({src})"

        if verdict == "INSTANT_DISTRACT" and (now - _STATE["last_alert_ts"] > 45.0):
            with _LOCK:
                _STATE["distractions"] += 1
                _STATE["alert_tier"] = min(3, _STATE["alert_tier"] + 1)
                _STATE["last_alert_ts"] = now
                _STATE["focus_score"] = max(0, _STATE["focus_score"] - 8)
            if _STATE["auto_minimize"] and _STATE["alert_tier"] >= 2:
                minimize_foreground_window()
                _notify(f"Autonomous Guard: {win[:35]} minimize kar diya hai, wapas {_STATE['subject']} par aao.")
            else:
                _notify(f"Tier-{_STATE['alert_tier']} Alert: {win[:38]} band karo, abhi {_STATE['subject']} ka time hai.")
        elif verdict == "DISTRACTION":
            if _STATE["distract_since"] == 0.0:
                _STATE["distract_since"] = now
            elif (now - _STATE["distract_since"] >= 15.0) and (now - _STATE["last_alert_ts"] > 45.0):
                with _LOCK:
                    _STATE["distractions"] += 1
                    _STATE["last_alert_ts"] = now
                    _STATE["focus_score"] = max(0, _STATE["focus_score"] - 5)
                _notify(f"AI Focus Alert: '{win[:38]}' study content nahi lag raha, wapas padhai par aao.")
        else:
            _STATE["distract_since"] = 0.0

        if mode == "pomodoro":
            elapsed = now - _STATE["phase_start"]
            if _STATE["pomodoro_phase"] == "focus" and elapsed >= 1500.0:
                _STATE["blocks_done"] += 1
                _STATE["pomodoro_phase"] = "break"
                _STATE["phase_start"] = now
                brk_min = 15 if (_STATE["blocks_done"] % 4 == 0) else 5
                _notify(f"Pomodoro block {_STATE['blocks_done']} complete! {brk_min} minute ka break le lo.")
            elif _STATE["pomodoro_phase"] == "break":
                brk_s = 900.0 if (_STATE["blocks_done"] % 4 == 0) else 300.0
                if elapsed >= brk_s:
                    _STATE["pomodoro_phase"] = "focus"
                    _STATE["phase_start"] = now
                    _notify("Break over! Next 25 minute deep focus block shuru karo.")

        if now - last_cam >= _STATE["interval_s"]:
            last_cam = now
            _run_focus_check(announce=True)

        _STOP.wait(5.0 if mode == "study_session" else 10.0)


def run(parameters: dict[str, Any] | None = None, player: Any = None, session_memory: Any = None) -> str:
    global _THREAD, _PLAYER
    if player is not None:
        _PLAYER = player

    params = parameters or {}
    action = str(params.get("action") or "status").strip().lower()

    if action == "stop":
        _STOP.set()
        _save_report()
        with _LOCK:
            _STATE["active"] = False
        return (
            f"Study Protocol v5.1 FULL HYPERION stopped. Final Score={_STATE['focus_score']}%, "
            f"Distractions={_STATE['distractions']}, Drowsy={_STATE['drowsy_checks']}."
        )

    if action == "check_now":
        return _run_focus_check(announce=True)

    if action == "report":
        return (
            f"Subject={_STATE['subject']} | Score={_STATE['focus_score']}% | "
            f"Checks={_STATE['checks']} | Distractions={_STATE['distractions']} | "
            f"Away={_STATE['away_checks']} | Drowsy={_STATE['drowsy_checks']} | "
            f"Yawn={_STATE['yawn_checks']} | Screen={_STATE['last_verdict']}"
        )

    if action == "status":
        return (
            f"active={_STATE['active']}, mode={_STATE['mode']}, subject={_STATE['subject']}, "
            f"score={_STATE['focus_score']}%, interval_min={_STATE['interval_s'] // 60}, "
            f"screen={_STATE['last_verdict']}, last_cam={_STATE['last_cam']}"
        )

    if action == "start":
        mode = str(params.get("mode") or "study_session").strip().lower()
        subj = str(params.get("subject") or "General").strip()
        auto_min = bool(params.get("auto_minimize", False))
        mins = params.get("interval_minutes")
        if mins is not None:
            try:
                interval_s = max(60, int(mins) * 60)
            except Exception:
                interval_s = 900 if mode == "study_session" else 1500
        else:
            interval_s = 900 if mode == "study_session" else 1500

        now = time.monotonic()
        with _LOCK:
            _STATE.update({
                "active": True, "mode": mode, "subject": subj,
                "interval_s": interval_s, "auto_minimize": auto_min,
                "started_at": now, "phase_start": now, "pomodoro_phase": "focus",
                "checks": 0, "focused_checks": 0, "away_checks": 0,
                "drowsy_checks": 0, "yawn_checks": 0, "distractions": 0,
                "focus_score": 100, "distract_since": 0.0, "alert_tier": 0, "blocks_done": 0,
            })

        _STOP.clear()
        if _THREAD is None or not _THREAD.is_alive():
            _THREAD = threading.Thread(target=_background_loop, daemon=True)
            _THREAD.start()

        return (
            f"Study Protocol v5.1 FULL HYPERION active silently ({mode}, {subj}) — "
            f"MediaPipe Tasks Iris-Gaze + AI Semantic YouTube Judge every {interval_s // 60} min."
        )

    return "Unknown action. Use start, stop, status, check_now, or report."


def handler(parameters: dict[str, Any] | None = None, player: Any = None, session_memory: Any = None) -> dict[str, Any]:
    res = run(parameters, player=player, session_memory=session_memory)
    return {"ok": True, "spoken_summary": res, "result": res}
