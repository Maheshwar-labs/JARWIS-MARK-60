# ==============================================================================
# JARVIS / FRIDAY / MAYA Plugin: Physics Wallah (PW) ULTIMATE Controller v4.0 PRO
# Unified from: Enhancer-for-PW + PenPencil-Player + PW-Study-Extension +
#               pw-client v3.0 + pw-video-downloader
# ==============================================================================

"""
plugins/pw_control.py — Complete Physics Wallah (study.pw.live) AI Plugin.
"""

from __future__ import annotations

import base64
import time
import os
import platform
import shutil
import subprocess
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from core.pw_api_client import (
    batch_subjects,
    chapter_contents,
    download_file,
    download_video_hls,
    get_announcements,
    get_dashboard_stats,
    get_recent_lectures,
    get_token,
    list_batches,
    save_token,
    subject_chapters,
    verify_token,
)
from core.pw_browser_agent import run_autonomous_pw_task
try:
    from core.repw_tracker import (
        capture_drm_safe_slide,
        download_repw_timeline_slide,
        get_repw_analytics,
        open_repw_slide_lightbox,
        sync_live_pw_telemetry,
        toggle_repw_cursor_autohide,
        toggle_repw_smart_dark_mode,
        toggle_repw_truetime_overlay,
    )
except Exception:
    capture_drm_safe_slide = None
    download_repw_timeline_slide = None
    get_repw_analytics = None
    open_repw_slide_lightbox = None
    sync_live_pw_telemetry = None
    toggle_repw_cursor_autohide = None
    toggle_repw_smart_dark_mode = None
    toggle_repw_truetime_overlay = None
from core.pw_cdp_bridge import build_pw_js, cdp_eval_js, cdp_list_pw_tabs

PLUGIN = {
    "level": "basic",
    "label": "Physics Wallah (PW) ULTIMATE Autonomous Suite v5",
    "summary": (
        "Complete PW control: live video playback, 0.25x-4x speed, Skip Silence, 500% Volume Booster, "
        "Ear Protection, Quality Lock, Promo Skipper, Poll Closer, Dark Mode, Focus Mode, Right-Click Unlock, "
        "Native PDF, Class Notes Download, Topic Timestamps & Topic Jump, Slide Copy/Screenshot, "
        "Enrolled Batches, Subjects, Chapters, DPPs, Announcements, Stats, HLS Video Download & Diagnostics."
    ),
    "name": "pw_controller",
    "description": (
        "Master controller for Physics Wallah (pw.live / study.pw.live / api.penpencil.co). "
        "Live Player Actions: play_pause, play, pause, resume, forward, rewind, seek_time, seek_percent, restart, "
        "set_speed (0.25-4.0), speed_up, speed_down, speed_reset, mute, volume_up, volume_down, set_volume, "
        "volume_boost (100-500%), ear_protection, skip_silence, set_quality (240p/360p/480p/720p/1080p/auto), "
        "fullscreen, skip_promo, close_poll, focus_mode, dark_mode, enable_right_click, hide_timestamps, "
        "auto_pause, native_pdf, download_class_notes, get_timelines, jump_to_topic, copy_current_slide, "
        "open_recent_lecture, toggle_notes, toggle_timeline, toggle_doubt, toggle_chat, status, screenshot, "
        "open_pw (home/batches/khazana/tests/library), quick_exit. "
        "Direct Backend API Actions: list_batches, batch_subjects, subject_chapters, chapter_contents "
        "(notes/lectures/dpp_pdf/dpp/dpp_videos), announcements, dashboard_stats, recent_lectures, "
        "verify_token, save_token, download_pdf, download_video, repw_analytics, sync_study_time, repw_overlay, repw_autohide, repw_dark, repw_lightbox, repw_download_slide, drm_screenshot, diagnose."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "PW action to execute."},
            "seconds": {"type": "INTEGER", "description": "Seconds to forward/rewind or jump to (default 10)."},
            "timestamp": {"type": "STRING", "description": "Timestamp e.g. '45:20' or '1:12:05'."},
            "percent": {"type": "INTEGER", "description": "Percentage (0-100) for seek/volume or 100-500 for boost."},
            "speed": {"type": "NUMBER", "description": "Exact playback speed (0.25 to 4.0)."},
            "silence_speed": {"type": "NUMBER", "description": "Speed during silence (1.5 to 6.0, default 3.5)."},
            "boost_percent": {"type": "INTEGER", "description": "Volume boost 100-500% (default 200)."},
            "quality": {"type": "STRING", "description": "Quality: '240p', '360p', '480p', '720p', '1080p', or 'auto'."},
            "section": {"type": "STRING", "description": "PW section: home, batches, khazana, tests, library."},
            "topic": {"type": "STRING", "description": "Topic keyword for jump_to_topic."},
            "task": {"type": "STRING", "description": "ONLY use with action=autonomous_task when user explicitly asks for multi-step autonomous clicking. NEVER use for speed, play/pause, batches, or normal controls."},
            "batch_id": {"type": "STRING", "description": "PW batch_id for subjects/chapters/announcements/stats."},
            "sub_id": {"type": "STRING", "description": "PW subject_id for subject_chapters/chapter_contents."},
            "chapter_id": {"type": "STRING", "description": "PW chapter_id for chapter_contents."},
            "content_type": {"type": "STRING", "description": "notes, lectures, dpp_pdf, dpp, dpp_videos, or all."},
            "url": {"type": "STRING", "description": "Direct PDF or video URL for download_pdf / download_video."},
            "filename": {"type": "STRING", "description": "Output filename for download_pdf / download_video."},
            "token": {"type": "STRING", "description": "PW Bearer token for save_token."},
            "enabled": {"type": "BOOLEAN", "description": "True/False for toggles."},
            "steps": {"type": "INTEGER", "description": "Steps for volume/speed up/down (default 1)."},
        },
        "required": ["action"],
    },
}

TOOL = PLUGIN

PW_URLS = {
    "home": "https://www.pw.live/study/batches",
    "batches": "https://www.pw.live/study/batches/my-batches",
    "khazana": "https://www.pw.live/study/khazana",
    "tests": "https://www.pw.live/study/test-series",
    "library": "https://www.pw.live/study/library",
}

_ALIASES = {
    "play": "play", "resume": "play", "unpause": "play",
    "pause": "pause", "stop": "pause", "toggle": "play_pause", "play_pause": "play_pause",
    "forward": "forward", "ff": "forward", "rewind": "rewind", "back": "rewind",
    "seek": "seek_time", "seek_time": "seek_time", "jump": "seek_time",
    "seek_percent": "seek_percent", "restart": "restart",
    "speed": "set_speed", "set_speed": "set_speed",
    "speed_up": "speed_up", "faster": "speed_up",
    "speed_down": "speed_down", "slower": "speed_down",
    "speed_reset": "speed_reset", "normal_speed": "speed_reset",
    "mute": "mute", "unmute": "mute",
    "volume_up": "volume_up", "volume_down": "volume_down", "set_volume": "set_volume",
    "boost": "volume_boost", "volume_boost": "volume_boost", "volume_booster": "volume_boost",
    "ear_protection": "ear_protection", "volume_balancer": "ear_protection",
    "skip_silence": "skip_silence", "silence": "skip_silence",
    "quality": "set_quality", "set_quality": "set_quality",
    "fullscreen": "fullscreen", "full_screen": "fullscreen",
    "skip_ad": "skip_promo", "skip_promo": "skip_promo",
    "close_poll": "close_poll", "poll": "close_poll",
    "focus": "focus_mode", "focus_mode": "focus_mode",
    "dark": "dark_mode", "dark_mode": "dark_mode",
    "right_click": "enable_right_click", "enable_right_click": "enable_right_click",
    "hide_timestamps": "hide_timestamps", "auto_pause": "auto_pause",
    "native_pdf": "native_pdf", "pdf": "native_pdf",
    "download_notes": "download_class_notes", "download_class_notes": "download_class_notes",
    "timelines": "get_timelines", "get_timelines": "get_timelines", "topics": "get_timelines",
    "jump_topic": "jump_to_topic", "jump_to_topic": "jump_to_topic",
    "copy_slide": "copy_current_slide", "copy_current_slide": "copy_current_slide",
    "open_recent": "open_recent_lecture", "open_recent_lecture": "open_recent_lecture",
    "notes": "toggle_notes", "toggle_notes": "toggle_notes",
    "timeline": "toggle_timeline", "toggle_timeline": "toggle_timeline",
    "doubt": "toggle_doubt", "doubts": "toggle_doubt", "toggle_doubt": "toggle_doubt",
    "chat": "toggle_chat", "toggle_chat": "toggle_chat",
    "status": "status", "time_left": "status", "finish_time": "status",
    "screenshot": "screenshot", "slide": "screenshot", "capture": "screenshot",
    "open": "open_pw", "open_pw": "open_pw",
    "exit": "quick_exit", "quick_exit": "quick_exit",
    "batches": "list_batches", "list_batches": "list_batches",
    "subjects": "batch_subjects", "batch_subjects": "batch_subjects",
    "chapters": "subject_chapters", "subject_chapters": "subject_chapters",
    "contents": "chapter_contents", "chapter_contents": "chapter_contents",
    "announcements": "announcements", "announcement": "announcements",
    "stats": "dashboard_stats", "dashboard_stats": "dashboard_stats",
    "recent": "recent_lectures", "recent_lectures": "recent_lectures",
    "verify_token": "verify_token", "save_token": "save_token",
    "download_pdf": "download_pdf", "download_video": "download_video",
    "diagnose": "diagnose", "check": "diagnose",
    "autonomous": "autonomous_task", "autonomous_task": "autonomous_task", "agent": "autonomous_task", "auto": "autonomous_task",
}


def _emit_ui(player: Any, msg: str) -> str:
    if player is not None:
        try:
            if hasattr(player, "write_log"):
                player.write_log(f"PW: {msg}")
            if hasattr(player, "show_content"):
                player.show_content("📚 PHYSICS WALLAH", msg)
        except Exception:
            pass
    return msg


def _pw_launcher_hint() -> str:
    return "scripts/LAUNCH_PW_CHROME.bat" if platform.system() == "Windows" else "./launch_pw_chrome.sh (ya 'open PW' bolo)"


def _launch_cdp_browser(url: str) -> tuple[bool, str]:
    """Launch Chrome/Edge/Brave/Chromium with --remote-debugging-port=9222 on Windows, macOS, or Linux."""
    sys_os = platform.system()
    if sys_os == "Windows":
        bat = Path("scripts/LAUNCH_PW_CHROME.bat")
        if bat.exists():
            os.startfile(str(bat))
            return True, "dedicated CDP Chrome (Windows scripts/LAUNCH_PW_CHROME.bat, port 9222)"
        profile = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PW_AI_Browser_Profile"
        candidates = [
            Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", "")) / "BraveSoftware/Brave-Browser/Application/brave.exe",
        ]
        exe = next((str(p) for p in candidates if p.is_file()), None) or shutil.which("chrome") or shutil.which("msedge")
    elif sys_os == "Darwin":
        profile = Path.home() / "Library" / "Application Support" / "PW_AI_Browser_Profile"
        candidates = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
        ]
        exe = next((str(p) for p in candidates if p.is_file()), None)
    else:
        profile = Path.home() / ".config" / "pw_ai_browser_profile"
        exe = next(
            (shutil.which(b) for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser", "microsoft-edge") if shutil.which(b)),
            None,
        )

    if not exe:
        return False, ""
    profile.mkdir(parents=True, exist_ok=True)
    cmd = [
        exe,
        "--remote-debugging-port=9222",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        url,
    ]
    kwargs: dict[str, Any] = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys_os != "Windows":
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, **kwargs)
    return True, f"dedicated CDP browser ({Path(exe).name} on {sys_os}, port 9222)"


def _diagnose() -> str:
    tabs = cdp_list_pw_tabs()
    cdp_ok = len(tabs) > 0
    tok_ok = bool(get_token())
    try:
        import pyautogui  # noqa: F401
        kb_ok = True
    except Exception:
        kb_ok = False
    lines = [
        f"• OS: {platform.system()} ({platform.machine()})",
        f"• Chrome/Edge CDP (Port 9222/9223): {'CONNECTED (' + str(len(tabs)) + ' PW tab)' if cdp_ok else 'NOT CONNECTED (run ' + _pw_launcher_hint() + ')'}",
        f"• PW Auth Token: {'FOUND & READY' if tok_ok else 'MISSING (login in PW Chrome tab)'}",
        f"• Keyboard Fallback (pyautogui): {'READY' if kb_ok else 'NOT INSTALLED'}",
    ]
    if tabs:
        lines.append(f"• Active PW Tab: {tabs[0].get('title', 'PW')} ({str(tabs[0].get('url', ''))[:70]})")
    return "\n".join(lines)


def _focus_pw_window() -> bool:
    keywords = ("physics wallah", "pw.live", "pw ", "arjuna", "lakshya", "yakeen", "prayas", "penpencil")
    # 1. Cross-platform pywinctl (Windows, macOS, Linux)
    try:
        import pywinctl as pwc
        for win in pwc.getAllWindows():
            title = (win.title or "").lower()
            if any(k in title for k in keywords):
                if getattr(win, "isMinimized", False):
                    win.restore()
                win.activate()
                time.sleep(0.18)
                return True
    except Exception:
        pass
    # 2. Windows fallback via pygetwindow
    try:
        import pygetwindow as gw
        for win in gw.getAllWindows():
            title = (win.title or "").lower()
            if any(k in title for k in keywords):
                if win.isMinimized:
                    win.restore()
                win.activate()
                time.sleep(0.18)
                return True
    except Exception:
        pass
    # 3. Linux wmctrl fallback
    if platform.system() == "Linux" and shutil.which("wmctrl"):
        for kw in ("Physics Wallah", "PW Video Player", "pw.live"):
            res = subprocess.run(["wmctrl", "-a", kw], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if res.returncode == 0:
                time.sleep(0.18)
                return True
    return False


def _keyboard_fallback(action: str, params: dict[str, Any]) -> str:
    if not _focus_pw_window():
        return "Physics Wallah window nahi mili. Pehle PW kholo ya 'open PW' bolo."
    try:
        import pyautogui
    except ImportError:
        return "pyautogui installed nahi hai aur Chrome CDP (port 9222) bhi off hai."

    sec = max(5, int(params.get("seconds") or 10))
    steps = max(1, int(params.get("steps") or 1))

    if action in ("play_pause", "play", "pause"):
        pyautogui.press("space")
        return "PW playback toggled (keyboard fallback)."
    if action == "forward":
        for _ in range(max(1, sec // 10)):
            pyautogui.press("right")
        return f"PW forwarded ~{sec}s (keyboard fallback)."
    if action == "rewind":
        for _ in range(max(1, sec // 10)):
            pyautogui.press("left")
        return f"PW rewound ~{sec}s (keyboard fallback)."
    if action == "mute":
        pyautogui.press("m")
        return "PW mute toggled (keyboard fallback)."
    if action == "volume_up":
        for _ in range(steps * 2):
            pyautogui.press("up")
        return "PW volume increased (keyboard fallback)."
    if action == "volume_down":
        for _ in range(steps * 2):
            pyautogui.press("down")
        return "PW volume decreased (keyboard fallback)."
    if action == "fullscreen":
        pyautogui.press("f")
        return "PW fullscreen toggled (keyboard fallback)."

    hk_map = {
        "speed_up": ("h", "PW speed increased (hotkey 'h')."),
        "speed_down": ("j", "PW speed decreased (hotkey 'j')."),
        "speed_reset": ("l", "PW speed reset to 1.0x (hotkey 'l')."),
        "toggle_chat": ("c", "PW Live Chat toggled (hotkey 'c')."),
        "toggle_timeline": ("t", "PW Note Timeline toggled (hotkey 't')."),
        "toggle_notes": ("n", "PW Notes toggled (hotkey 'n')."),
        "toggle_doubt": ("d", "PW Doubt panel toggled (hotkey 'd')."),
        "quick_exit": ("e", "PW Quick Exit triggered (hotkey 'e')."),
    }
    if action in hk_map:
        key, msg = hk_map[action]
        for _ in range(steps if "speed" in action else 1):
            pyautogui.press(key)
        return msg

    return (
        f"Action '{action}' ke liye live browser DOM access chahiye. "
        f"{_pw_launcher_hint()} chalao (dedicated Chrome profile on port 9222) taaki saare 46+ PW features 100% chal sakein."
    )


def run(parameters: dict[str, Any] | None = None, player: Any = None, session_memory: Any = None) -> str:
    params = parameters or {}
    raw_action = str(params.get("action") or "").strip().lower()
    action = _ALIASES.get(raw_action, raw_action)
    if not action:
        return _emit_ui(player, "Please specify a Physics Wallah action (e.g. play_pause, set_speed, skip_silence, list_batches, diagnose).")

    # Autonomous Browser-Use 1.0 Agent
    if action == "autonomous_task":
        return _emit_ui(player, run_autonomous_pw_task(str(params.get("task") or params.get("topic") or "")))

    # Complete rePW Suite Actions (Analytics, Streak, TrueTime Overlay, Auto-Hide, Smart Dark Mode, Lightbox & DRM Slide)
    if action == "repw_analytics":
        if callable(sync_live_pw_telemetry):
            try: sync_live_pw_telemetry()
            except Exception: pass
        msg = get_repw_analytics() if callable(get_repw_analytics) else "rePW tracker unavailable."
        return _emit_ui(player, msg)
    if action == "sync_study_time":
        st = sync_live_pw_telemetry() if callable(sync_live_pw_telemetry) else {"ok": False}
        return _emit_ui(player, f"rePW live study telemetry synced: {st}")
    if action == "repw_overlay":
        msg = toggle_repw_truetime_overlay(params.get("enabled")) if callable(toggle_repw_truetime_overlay) else "rePW overlay unavailable."
        return _emit_ui(player, msg)
    if action == "repw_autohide":
        msg = toggle_repw_cursor_autohide(params.get("enabled")) if callable(toggle_repw_cursor_autohide) else "rePW autohide unavailable."
        return _emit_ui(player, msg)
    if action == "repw_dark":
        msg = toggle_repw_smart_dark_mode(params.get("enabled")) if callable(toggle_repw_smart_dark_mode) else "rePW smart dark mode unavailable."
        return _emit_ui(player, msg)
    if action == "repw_lightbox":
        msg = open_repw_slide_lightbox() if callable(open_repw_slide_lightbox) else "rePW lightbox unavailable."
        return _emit_ui(player, msg)
    if action == "repw_download_slide":
        msg = download_repw_timeline_slide() if callable(download_repw_timeline_slide) else "rePW slide download unavailable."
        return _emit_ui(player, msg)
    if action == "drm_screenshot":
        msg = capture_drm_safe_slide() if callable(capture_drm_safe_slide) else "DRM screenshot unavailable."
        return _emit_ui(player, msg)

    # Diagnostics
    if action == "diagnose":
        return _emit_ui(player, _diagnose())

    # Direct Navigation
    if action == "open_pw":
        sec = str(params.get("section") or "batches").strip().lower()
        url = PW_URLS.get(sec, PW_URLS["batches"])
        if cdp_list_pw_tabs():
            cdp_eval_js(f"(() => {{ window.location.href = {url!r}; return {{ok:true}}; }})()", timeout=3.0)
            return _emit_ui(player, f"Physics Wallah ({sec}) live CDP browser mein khol diya hai.")
        launched, desc = _launch_cdp_browser(url)
        if launched:
            return _emit_ui(player, f"Physics Wallah ({sec}) {desc} mein launch kar diya hai.")
        webbrowser.open(url)
        return _emit_ui(player, f"Opened Physics Wallah ({sec}): {url}")

    # Direct Backend API & Download Actions
    if action == "save_token":
        return _emit_ui(player, save_token(str(params.get("token") or "")))
    if action == "verify_token":
        return _emit_ui(player, verify_token())
    if action == "list_batches":
        return _emit_ui(player, list_batches())
    if action == "batch_subjects":
        return _emit_ui(player, batch_subjects(str(params.get("batch_id") or "")))
    if action == "subject_chapters":
        return _emit_ui(player, subject_chapters(str(params.get("batch_id") or ""), str(params.get("sub_id") or "")))
    if action == "chapter_contents":
        return _emit_ui(
            player,
            chapter_contents(
                str(params.get("batch_id") or ""),
                str(params.get("sub_id") or ""),
                str(params.get("chapter_id") or ""),
                str(params.get("content_type") or "notes"),
            ),
        )
    if action == "announcements":
        return _emit_ui(player, get_announcements(str(params.get("batch_id") or "")))
    if action == "dashboard_stats":
        return _emit_ui(player, get_dashboard_stats(str(params.get("batch_id") or "")))
    if action == "recent_lectures":
        return _emit_ui(player, get_recent_lectures())
    if action == "download_pdf":
        return _emit_ui(player, download_file(str(params.get("url") or ""), params.get("filename")))
    if action == "download_video":
        return _emit_ui(player, download_video_hls(str(params.get("url") or ""), str(params.get("filename") or "PW_Lecture")))

    # Layer 1: Live Chrome/Edge CDP JS Bridge
    js = build_pw_js(action, params)
    res = cdp_eval_js(js)
    if isinstance(res, dict) and ("msg" in res or "ok" in res):
        if action == "screenshot" and res.get("ok") and res.get("b64"):
            desk = Path.home() / "Desktop"
            out_dir = (desk / "PW_Slides") if desk.exists() else (Path.home() / "PW_Slides")
            out_dir.mkdir(parents=True, exist_ok=True)
            fname = out_dir / f"PW_Slide_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            fname.write_bytes(base64.b64decode(res["b64"]))
            return _emit_ui(player, f"PW board screenshot saved: {fname}")
        if action == "download_class_notes" and res.get("ok") and res.get("pdf_url"):
            dl_msg = download_file(str(res["pdf_url"]), str(res.get("name") or "PW_Class_Notes.pdf"))
            return _emit_ui(player, dl_msg)
        if action == "copy_current_slide" and res.get("ok") and res.get("slide_url"):
            dl_msg = download_file(str(res["slide_url"]), f"PW_Slide_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
            return _emit_ui(player, f"{res.get('msg')} {dl_msg}")
        return _emit_ui(player, str(res.get("msg") or "Done."))

    # Layer 2: Automatic Keyboard Fallback
    return _emit_ui(player, _keyboard_fallback(action, params))


def handler(parameters: dict[str, Any] | None = None, player: Any = None, session_memory: Any = None) -> dict[str, Any]:
    msg = run(parameters, player=player, session_memory=session_memory)
    return {"ok": True, "spoken_summary": msg, "result": msg}
