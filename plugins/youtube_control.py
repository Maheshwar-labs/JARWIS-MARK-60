"""
Autonomous YouTube Control Engine (v3.3 — Hybrid CDP + Portless UIA)
========================================
Developer-grade, three-layer YouTube automation plugin with Chrome DevTools
Protocol (CDP) primary transport and full portless Windows UI Automation (UIA) + native shortcut fallback.

Architecture
------------
Layer 1 — Deterministic CDP & YouTube `#movie_player` API (sub-100ms, 0 LLM tokens)
  - Attaches directly to an existing Chromium/Chrome debug session via WebSocket.
  - Full DOM & media control: search, index/title video selection, playback,
    exact speed, exact seeking, quality locking via `#movie_player`, chapter
    navigation, A-B loop repeat, PiP, ad skipping, SponsorBlock K-anonymity
    segment skipping, background auto-guard (ads + sponsors), like/dislike,
    subscribe, Watch Later, share/copy URL, and commenting.

Layer 2 — Transcript Intelligence (Zero-vision semantic navigation)
  - Fetches timestamped transcripts (compatible with both youtube-transcript-api
    v1.x and legacy v0.x) to jump directly to a spoken topic (`transcript_jump`)
    or extract recent spoken context around the current playback timestamp
    (`transcript_context`).

Layer 3 — Open-Ended Autonomous Agent (`browser-use` 1.x / 0.x over CDP)
  - Executes arbitrary multi-step YouTube tasks on the attached browser session
    using accessibility-tree ultrafast mode (`use_vision=False`, telemetry off,
    domain-scoped to YouTube).

Configuration (Environment Variables)
-------------------------------------
  YOUTUBE_CDP_PORT          Preferred Chrome debugging port (auto-scans common ports)
  YOUTUBE_CHROME_PROFILE    Custom user-data-dir for `launch_chrome`
  YOUTUBE_AUTONOMOUS_MODEL  Optional LLM model override for Layer 3 tasks
  YOUTUBE_TRANSCRIPT_LANGS  Comma-separated preferred transcript language codes
  SPONSORBLOCK_CATEGORIES   Comma-separated SponsorBlock categories to skip
"""
from __future__ import annotations

import asyncio
import ctypes
import difflib
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Plugin Tool Schema
# ─────────────────────────────────────────────────────────────────────────────
PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "YouTube Autonomous Controller",
    "summary": "3-layer YouTube automation: CDP + #movie_player, SponsorBlock, Transcript Jump, and browser-use agent.",
    "setup": [
        "Start Chrome with --remote-debugging-port=9222 (or set YOUTUBE_CDP_PORT) for full DOM & autonomous control.",
        "Falls back to OS media/browser shortcuts automatically when no debug port is open.",
    ],
    "name": "youtube_controller",
    "description": (
        "Developer-grade 3-layer YouTube automation engine (Chrome CDP + #movie_player API + "
        "SponsorBlock + Transcript Navigation + browser-use Autonomous Agent + hotkey fallback). "
        "Always invoke this tool for YouTube operations and report only verified tool results. "
        "Actions: "
        "'search' (query, optional play_first=true), "
        "'click_video' (1-based index OR title query for full videos across search/home/sidebar), "
        "'list_videos' (enumerate clickable full videos, excluding Shorts by default), "
        "'list_shorts' (enumerate visible YouTube Shorts), "
        "'click_short' (open a visible Short by 1-based index or title query), "
        "'play', 'pause', 'toggle', 'restart', 'next', 'previous', "
        "'set_speed' (0.25-4.0), 'speed_up', 'speed_down', "
        "'seek_forward', 'seek_backward', 'seek_to' (seconds/minutes/timestamp/percent), "
        "'set_quality' (auto/2160p/1440p/1080p/720p/480p/360p/240p/144p), "
        "'chapters' (list video chapters), 'jump_chapter' (by index or title), "
        "'ab_loop' (set start/end repeat loop or clear=true), 'loop' (toggle single-video loop), "
        "'skip_ad', 'skip_sponsor' (SponsorBlock skip), 'auto_guard' (start/stop/status background ad+sponsor skipper), "
        "'transcript_jump' (jump to exact timestamp where a topic is spoken), "
        "'transcript_context' (read recent spoken transcript around current playback time), "
        "'autonomous' (run an open-ended multi-step YouTube task via browser-use over CDP), "
        "'volume_up', 'volume_down', 'set_volume' (0-100), 'mute', 'unmute', "
        "'like', 'dislike', 'subscribe', 'save_watch_later', 'share', 'copy_link', 'comment', "
        "'fullscreen', 'theater_mode', 'miniplayer', 'pip', 'captions', 'scroll', 'status', 'launch_chrome'."
    ),
    "brief": (
        "Full autonomous YouTube control: search, list/click videos or Shorts by index/title, playback, speed, seek, "
        "quality, chapters, A-B loop, skip ad/sponsor, auto-guard, transcript topic jump, "
        "like/dislike/subscribe/comment, and open-ended autonomous tasks."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "Operation: 'search', 'click_video', 'list_videos', 'list_shorts', 'click_short', 'play', 'pause', 'toggle', 'restart', "
                    "'next', 'previous', 'set_speed', 'speed_up', 'speed_down', 'seek_forward', 'seek_backward', "
                    "'seek_to', 'set_quality', 'chapters', 'jump_chapter', 'ab_loop', 'loop', 'skip_ad', "
                    "'skip_sponsor', 'auto_guard', 'transcript_jump', 'transcript_context', 'autonomous', "
                    "'volume_up', 'volume_down', 'set_volume', 'mute', 'unmute', 'like', 'dislike', "
                    "'subscribe', 'save_watch_later', 'share', 'copy_link', 'comment', 'fullscreen', "
                    "'theater_mode', 'miniplayer', 'pip', 'captions', 'scroll', 'status', 'launch_chrome'."
                ),
            },
            "query": {
                "type": "STRING",
                "description": "Search query, target video/chapter title, or spoken topic for 'transcript_jump'.",
            },
            "task": {
                "type": "STRING",
                "description": "Open-ended multi-step instruction for action='autonomous'.",
            },
            "index": {
                "type": "INTEGER",
                "description": "1-based index for 'click_video', 'click_short', or 'jump_chapter'.",
            },
            "content_type": {
                "type": "STRING",
                "description": "Optional media filter for list/click actions: 'video' (default), 'short', or 'all'.",
            },
            "play_first": {
                "type": "BOOLEAN",
                "description": "When action='search', immediately open the first video result.",
            },
            "speed": {
                "type": "NUMBER",
                "description": "Playback rate (0.25 to 4.0) for 'set_speed'.",
            },
            "quality": {
                "type": "STRING",
                "description": "Target video quality for 'set_quality' (e.g. '1080p', '720p', '480p', 'auto').",
            },
            "seconds": {
                "type": "NUMBER",
                "description": "Duration or position in seconds for seek actions or 'transcript_context' window.",
            },
            "minutes": {
                "type": "NUMBER",
                "description": "Duration or position in minutes for seek actions.",
            },
            "timestamp": {
                "type": "STRING",
                "description": "Timestamp string ('MM:SS' or 'HH:MM:SS') for 'seek_to'.",
            },
            "percent": {
                "type": "NUMBER",
                "description": "Percentage (0-100) for 'seek_to'.",
            },
            "start": {
                "type": "STRING",
                "description": "Loop start timestamp/seconds for 'ab_loop'.",
            },
            "end": {
                "type": "STRING",
                "description": "Loop end timestamp/seconds for 'ab_loop'.",
            },
            "clear": {
                "type": "BOOLEAN",
                "description": "Set true to clear an active 'ab_loop'.",
            },
            "mode": {
                "type": "STRING",
                "description": "Sub-mode for 'auto_guard' ('start', 'stop', 'status').",
            },
            "volume": {
                "type": "NUMBER",
                "description": "Exact volume (0-100) for 'set_volume'.",
            },
            "steps": {
                "type": "INTEGER",
                "description": "Step count for relative volume or speed changes.",
            },
            "text": {
                "type": "STRING",
                "description": "Comment body for 'comment'.",
            },
            "direction": {
                "type": "STRING",
                "description": "Scroll direction ('down' or 'up').",
            },
            "max_steps": {
                "type": "INTEGER",
                "description": "Maximum reasoning steps for action='autonomous' (default 12).",
            },
            "port": {
                "type": "INTEGER",
                "description": "Optional Chrome CDP port override.",
            },
        },
        "required": ["action"],
    },
}

_ACTION_ALIASES: dict[str, str] = {
    "play": "play", "resume": "play", "unpause": "play", "start": "play",
    "pause": "pause", "stop": "pause",
    "toggle": "toggle", "play_pause": "toggle", "playpause": "toggle",
    "search": "search", "find": "search", "search_video": "search",
    "click_video": "click_video", "click": "click_video", "open_video": "click_video",
    "select_video": "click_video", "play_video": "click_video", "click_first": "click_video",
    "list_videos": "list_videos", "list": "list_videos", "visible_videos": "list_videos",
    "skip_ad": "skip_ad", "skip": "skip_ad", "skipad": "skip_ad",
    "skip_sponsor": "skip_sponsor", "sponsorblock": "skip_sponsor", "sponsor_skip": "skip_sponsor",
    "auto_guard": "auto_guard", "guard": "auto_guard", "auto_skip": "auto_guard",
    "set_speed": "set_speed", "speed": "set_speed", "playback_speed": "set_speed",
    "speed_up": "speed_up", "faster": "speed_up", "increase_speed": "speed_up",
    "speed_down": "speed_down", "slower": "speed_down", "decrease_speed": "speed_down",
    "seek_forward": "seek_forward", "forward": "seek_forward", "fast_forward": "seek_forward", "ff": "seek_forward",
    "seek_backward": "seek_backward", "backward": "seek_backward", "rewind": "seek_backward", "back": "seek_backward",
    "seek_to": "seek_to", "seek": "seek_to", "jump": "seek_to", "jump_to": "seek_to",
    "restart": "restart", "from_start": "restart",
    "set_quality": "set_quality", "quality": "set_quality", "resolution": "set_quality",
    "chapters": "chapters", "list_chapters": "chapters",
    "jump_chapter": "jump_chapter", "chapter": "jump_chapter",
    "ab_loop": "ab_loop", "repeat_segment": "ab_loop", "loop_segment": "ab_loop",
    "loop": "loop", "toggle_loop": "loop",
    "transcript_jump": "transcript_jump", "jump_topic": "transcript_jump", "find_topic": "transcript_jump",
    "transcript_context": "transcript_context", "recent_transcript": "transcript_context", "recap": "transcript_context",
    "autonomous": "autonomous", "agent": "autonomous", "auto_task": "autonomous", "run_task": "autonomous",
    "next": "next", "next_video": "next",
    "previous": "previous", "prev": "previous", "prev_video": "previous",
    "volume_up": "volume_up", "vol_up": "volume_up", "louder": "volume_up",
    "volume_down": "volume_down", "vol_down": "volume_down", "quieter": "volume_down",
    "set_volume": "set_volume", "volume": "set_volume",
    "mute": "mute", "unmute": "unmute", "toggle_mute": "mute",
    "like": "like", "like_video": "like",
    "dislike": "dislike", "dislike_video": "dislike",
    "subscribe": "subscribe", "unsubscribe": "subscribe",
    "save_watch_later": "save_watch_later", "watch_later": "save_watch_later", "save": "save_watch_later",
    "share": "share", "copy_link": "copy_link", "copy_url": "copy_link",
    "comment": "comment", "post_comment": "comment", "add_comment": "comment",
    "fullscreen": "fullscreen", "full_screen": "fullscreen",
    "theater_mode": "theater_mode", "theater": "theater_mode", "theatre": "theater_mode",
    "miniplayer": "miniplayer", "mini_player": "miniplayer",
    "pip": "pip", "picture_in_picture": "pip",
    "captions": "captions", "subtitles": "captions", "cc": "captions",
    "scroll": "scroll", "scroll_down": "scroll", "scroll_up": "scroll",
    "status": "status", "info": "status", "now_playing": "status",
    "launch_chrome": "launch_chrome", "open_chrome": "launch_chrome",
}

_QUALITY_MAP: dict[str, str] = {
    "auto": "auto",
    "2160p": "hd2160", "2160": "hd2160", "4k": "hd2160", "hd2160": "hd2160",
    "1440p": "hd1440", "1440": "hd1440", "2k": "hd1440", "hd1440": "hd1440",
    "1080p": "hd1080", "1080": "hd1080", "fhd": "hd1080", "hd1080": "hd1080",
    "720p": "hd720", "720": "hd720", "hd": "hd720", "hd720": "hd720",
    "480p": "large", "480": "large", "large": "large",
    "360p": "medium", "360": "medium", "medium": "medium",
    "240p": "small", "240": "small", "small": "small",
    "144p": "tiny", "144": "tiny", "tiny": "tiny",
}

_ORDINAL_WORDS: dict[str, int] = {
    "1": 1, "1st": 1, "first": 1,
    "2": 2, "2nd": 2, "second": 2,
    "3": 3, "3rd": 3, "third": 3,
    "4": 4, "4th": 4, "fourth": 4,
    "5": 5, "5th": 5, "fifth": 5,
    "6": 6, "6th": 6, "sixth": 6,
    "7": 7, "7th": 7, "seventh": 7,
    "8": 8, "8th": 8, "eighth": 8,
    "9": 9, "9th": 9, "ninth": 9,
    "10": 10, "10th": 10, "tenth": 10,
}

_DEFAULT_CDP_PORTS: tuple[int, ...] = (9222, 944, 9223, 9333)
_DEFAULT_SPONSORBLOCK_CATS: tuple[str, ...] = (
    "sponsor", "selfpromo", "interaction", "intro", "outro",
)
_SPONSOR_CACHE_LOCK = threading.Lock()
_SPONSOR_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_SPONSOR_CACHE_TTL_SEC = 1800.0


# ─────────────────────────────────────────────────────────────────────────────
# Pure Utilities
# ─────────────────────────────────────────────────────────────────────────────
def _fmt_time(seconds: float) -> str:
    total = max(0, int(round(seconds or 0.0)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _extract_video_id(url: str) -> Optional[str]:
    if not url:
        return None
    m = re.search(
        r"(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})",
        url,
    )
    return m.group(1) if m else None


def _parse_ordinal_query(text: str) -> Optional[int]:
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", (text or "").lower()).strip()
    if not cleaned:
        return None
    filler = {"video", "one", "result", "link", "item", "the", "click", "open", "play"}
    tokens = [t for t in cleaned.split() if t not in filler]
    if len(tokens) == 1 and tokens[0] in _ORDINAL_WORDS:
        return _ORDINAL_WORDS[tokens[0]]
    return None


def _parse_timestamp(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().lower()
    if not s:
        return None
    if ":" in s:
        try:
            nums = [float(p) for p in s.split(":")]
            if len(nums) == 2:
                return nums[0] * 60.0 + nums[1]
            if len(nums) == 3:
                return nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]
        except ValueError:
            return None
    total = 0.0
    matched = False
    for num, unit in re.findall(
        r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|m|min|mins|minute|minutes|s|sec|secs|second|seconds)\b",
        s,
    ):
        matched = True
        v = float(num)
        if unit.startswith("h"):
            total += v * 3600.0
        elif unit.startswith("m"):
            total += v * 60.0
        else:
            total += v
    if matched:
        return total
    try:
        return float(s)
    except ValueError:
        return None


def _copy_to_clipboard(text: str) -> bool:
    if not text:
        return False
    try:
        if sys.platform == "win32":
            proc = subprocess.Popen(["clip"], stdin=subprocess.PIPE)
            proc.communicate(text.encode("utf-16le"))
            return proc.returncode == 0
        if sys.platform == "darwin":
            proc = subprocess.Popen(["pbcopy"], stdin=subprocess.PIPE)
            proc.communicate(text.encode("utf-8"))
            return proc.returncode == 0
    except OSError:
        pass
    try:
        import pyperclip  # type: ignore[import-not-found]
        pyperclip.copy(text)
        return True
    except Exception:
        return False


def _score_text_match(query: str, target: str) -> float:
    q = " ".join(re.findall(r"\w+", (query or "").lower(), re.UNICODE))
    t = " ".join(re.findall(r"\w+", (target or "").lower(), re.UNICODE))
    if not q or not t:
        return 0.0
    if q in t:
        return 1.0
    q_words = [w for w in q.split() if len(w) >= 2]
    t_words = [w for w in t.split() if len(w) >= 2]
    if not q_words or not t_words:
        return difflib.SequenceMatcher(None, q, t).ratio()
    total = 0.0
    for qw in q_words:
        best = max((difflib.SequenceMatcher(None, qw, tw).ratio() for tw in t_words), default=0.0)
        if qw in t:
            best = max(best, 0.95)
        total += best
    return max(total / len(q_words), difflib.SequenceMatcher(None, q, t).ratio())


# ─────────────────────────────────────────────────────────────────────────────
# Chrome DevTools Protocol (CDP) Client
# ─────────────────────────────────────────────────────────────────────────────
def _candidate_ports(preferred_port: Optional[int] = None) -> list[int]:
    ports: list[int] = []
    if preferred_port and int(preferred_port) > 0:
        ports.append(int(preferred_port))
    for env_key in ("YOUTUBE_CDP_PORT", "CHROME_DEBUG_PORT"):
        raw = os.environ.get(env_key, "").strip()
        if raw.isdigit() and int(raw) not in ports:
            ports.append(int(raw))
    for p in _DEFAULT_CDP_PORTS:
        if p not in ports:
            ports.append(p)
    return ports


def _http_json(url: str, timeout: float = 1.5, method: str = "GET") -> Any:
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "YouTubeAutonomousController/3.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _find_cdp_port(preferred_port: Optional[int] = None) -> Optional[int]:
    for port in _candidate_ports(preferred_port):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.25)
        try:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return port
        except OSError:
            pass
        finally:
            sock.close()
    return None


def _list_cdp_pages(port: int) -> list[dict[str, Any]]:
    try:
        data = _http_json(f"http://127.0.0.1:{port}/json/list", timeout=1.5)
        return [t for t in data if isinstance(t, dict) and t.get("type") == "page"]
    except Exception:
        return []


def _pick_youtube_tab(port: int) -> Optional[dict[str, Any]]:
    pages = _list_cdp_pages(port)
    yt_pages = [
        t for t in pages
        if any(dom in (t.get("url") or "").lower() for dom in ("youtube.com", "youtu.be"))
    ]
    if not yt_pages:
        return None
    for pred in (
        lambda u: "/watch" in u or "/shorts/" in u or "/live/" in u,
        lambda u: "/results" in u,
        lambda u: True,
    ):
        for tab in yt_pages:
            if pred((tab.get("url") or "").lower()):
                return tab
    return yt_pages[0]


def _ws_connect(ws_url: str, timeout: float = 6.0):
    import websocket  # type: ignore[import-not-found]
    try:
        return websocket.create_connection(ws_url, timeout=timeout, suppress_origin=True)
    except TypeError:
        return websocket.create_connection(ws_url, timeout=timeout)


def _cdp_send(ws: Any, req_id: int, method: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    ws.send(json.dumps({"id": req_id, "method": method, "params": params or {}}))
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        raw = ws.recv()
        if not raw:
            break
        msg = json.loads(raw)
        if msg.get("id") == req_id:
            return msg
    raise TimeoutError(f"CDP timeout waiting for {method}")


def _cdp_open_new_tab(port: int, url: str) -> Optional[dict[str, Any]]:
    try:
        ver = _http_json(f"http://127.0.0.1:{port}/json/version", timeout=1.5)
        b_ws_url = ver.get("webSocketDebuggerUrl")
        if b_ws_url:
            ws = _ws_connect(b_ws_url, timeout=5.0)
            try:
                res = _cdp_send(ws, 1, "Target.createTarget", {"url": url})
                tid = (res.get("result") or {}).get("targetId")
                if tid:
                    time.sleep(0.4)
                    for t in _list_cdp_pages(port):
                        if t.get("id") == tid:
                            return t
            finally:
                ws.close()
    except Exception:
        pass
    enc = urllib.parse.quote(url, safe=":/?=&%#+-._~")
    for method in ("PUT", "GET"):
        try:
            tab = _http_json(f"http://127.0.0.1:{port}/json/new?{enc}", timeout=2.0, method=method)
            if isinstance(tab, dict) and tab.get("webSocketDebuggerUrl"):
                return tab
        except Exception:
            continue
    return None


def _cdp_eval(tab: dict[str, Any], js_body: str, *, bring_to_front: bool = False) -> Any:
    ws_url = tab.get("webSocketDebuggerUrl")
    if not ws_url:
        raise RuntimeError("Target tab does not expose a webSocketDebuggerUrl")
    ws = _ws_connect(ws_url, timeout=8.0)
    try:
        rid = 1
        if bring_to_front:
            try:
                _cdp_send(ws, rid, "Page.bringToFront")
                rid += 1
            except Exception:
                pass
        expr = f"(async () => {{\n{js_body}\n}})()"
        resp = _cdp_send(
            ws,
            rid,
            "Runtime.evaluate",
            {
                "expression": expr,
                "awaitPromise": True,
                "returnByValue": True,
                "userGesture": True,
            },
        )
        result = resp.get("result") or {}
        if "exceptionDetails" in result:
            exc = result["exceptionDetails"]
            desc = (exc.get("exception") or {}).get("description") or exc.get("text") or "JS evaluation error"
            raise RuntimeError(str(desc)[:240])
        return (result.get("result") or {}).get("value")
    finally:
        ws.close()


def _cdp_navigate(tab: dict[str, Any], url: str, *, bring_to_front: bool = True) -> None:
    ws_url = tab.get("webSocketDebuggerUrl")
    if not ws_url:
        raise RuntimeError("Target tab does not expose a webSocketDebuggerUrl")
    ws = _ws_connect(ws_url, timeout=8.0)
    try:
        rid = 1
        if bring_to_front:
            try:
                _cdp_send(ws, rid, "Page.bringToFront")
                rid += 1
            except Exception:
                pass
        _cdp_send(ws, rid, "Page.navigate", {"url": url})
    finally:
        ws.close()


def _launch_chrome_cdp(port: Optional[int] = None, url: str = "https://www.youtube.com") -> str:
    existing = _find_cdp_port(port)
    if existing is not None:
        if not _pick_youtube_tab(existing):
            _cdp_open_new_tab(existing, url)
        return f"Chrome CDP is already active on port {existing}."

    target_port = int(port or os.environ.get("YOUTUBE_CDP_PORT", "9222"))
    candidates = [
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    chrome_exe = next((c for c in candidates if c and os.path.isfile(c)), None)
    if not chrome_exe:
        return "Chrome/Chromium executable not found on this machine."

    profile_env = os.environ.get("YOUTUBE_CHROME_PROFILE", "").strip()
    profile_dir = Path(profile_env) if profile_env else (Path.home() / ".youtube_cdp_profile")
    profile_dir.mkdir(parents=True, exist_ok=True)

    popen_kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0)

    subprocess.Popen(
        [
            chrome_exe,
            f"--remote-debugging-port={target_port}",
            "--remote-allow-origins=*",
            f"--user-data-dir={profile_dir}",
            url,
        ],
        **popen_kwargs,
    )
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        if _find_cdp_port(target_port) == target_port:
            return f"Chrome launched with CDP enabled on port {target_port}."
        time.sleep(0.25)
    return f"Chrome launch requested on port {target_port}; waiting for debug socket."


# ─────────────────────────────────────────────────────────────────────────────
# SponsorBlock Privacy-Preserving K-Anonymity Client
# ─────────────────────────────────────────────────────────────────────────────
def _sponsorblock_categories() -> list[str]:
    raw = os.environ.get("SPONSORBLOCK_CATEGORIES", "").strip()
    if raw:
        cats = [c.strip() for c in raw.split(",") if c.strip()]
        if cats:
            return cats
    return list(_DEFAULT_SPONSORBLOCK_CATS)


def _fetch_sponsorblock_segments(video_id: str) -> list[dict[str, Any]]:
    if not video_id:
        return []
    now = time.monotonic()
    with _SPONSOR_CACHE_LOCK:
        cached = _SPONSOR_CACHE.get(video_id)
        if cached and (now - cached[0]) < _SPONSOR_CACHE_TTL_SEC:
            return cached[1]

    prefix = hashlib.sha256(video_id.encode("utf-8")).hexdigest()[:4]
    cats_q = urllib.parse.quote(json.dumps(_sponsorblock_categories()), safe="")
    url = f"https://sponsor.ajay.app/api/skipSegments/{prefix}?categories={cats_q}"
    segments: list[dict[str, Any]] = []
    try:
        data = _http_json(url, timeout=3.0)
        if isinstance(data, list):
            for entry in data:
                if isinstance(entry, dict) and entry.get("videoID") == video_id:
                    for seg in entry.get("segments") or []:
                        bounds = seg.get("segment")
                        if isinstance(bounds, list) and len(bounds) == 2:
                            segments.append({
                                "category": str(seg.get("category") or "sponsor"),
                                "start": float(bounds[0]),
                                "end": float(bounds[1]),
                                "action": str(seg.get("actionType") or "skip"),
                            })
    except urllib.error.HTTPError as e:
        if e.code != 404:
            logger.debug("SponsorBlock HTTP error: %s", e)
    except Exception as e:
        logger.debug("SponsorBlock lookup skipped: %s", e)

    segments.sort(key=lambda s: s["start"])
    with _SPONSOR_CACHE_LOCK:
        _SPONSOR_CACHE[video_id] = (now, segments)
    return segments


# ─────────────────────────────────────────────────────────────────────────────
# Background Auto-Guard Daemon (Auto Skip Ads + Auto Skip SponsorBlock)
# ─────────────────────────────────────────────────────────────────────────────
class _AutoGuard:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._ads_skipped = 0
        self._sponsors_skipped = 0
        self._port: Optional[int] = None

    def is_running(self) -> bool:
        with self._lock:
            return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def start(self, port: Optional[int] = None) -> str:
        with self._lock:
            if self._thread and self._thread.is_alive() and not self._stop.is_set():
                return self.status()
            self._port = port
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="yt-auto-guard", daemon=True)
            self._thread.start()
        return "Auto-Guard started (monitoring ads & SponsorBlock segments every 1.2s)."

    def stop(self) -> str:
        with self._lock:
            self._stop.set()
            t = self._thread
        if t and t.is_alive():
            t.join(timeout=2.5)
        return (
            f"Auto-Guard stopped (ads_skipped={self._ads_skipped}, "
            f"sponsors_skipped={self._sponsors_skipped})."
        )

    def status(self) -> str:
        state = "RUNNING" if self.is_running() else "STOPPED"
        return (
            f"Auto-Guard: {state} | ads_skipped={self._ads_skipped} | "
            f"sponsors_skipped={self._sponsors_skipped}"
        )

    def _loop(self) -> None:
        com_inited = _com_thread_init()
        try:
            self._loop_body()
        finally:
            if com_inited:
                _com_thread_uninit()

    def _loop_body(self) -> None:
        while not self._stop.wait(1.2):
            try:
                port = _find_cdp_port(self._port)
                if port is None:
                    if _portless_try_skip_ad_active():
                        self._ads_skipped += 1
                    continue
                tab = _pick_youtube_tab(port)
                if not tab:
                    continue
                vid = _extract_video_id(str(tab.get("url") or ""))
                state = _cdp_eval(
                    tab,
                    r"""
                    const sels = [
                      'button.ytp-skip-ad-button',
                      'button.ytp-ad-skip-button',
                      'button.ytp-ad-skip-button-modern',
                      'button[id^="skip-button"]',
                      '.ytp-ad-skip-button-container button'
                    ];
                    let adSkipped = false;
                    for (const s of sels) {
                      const b = document.querySelector(s);
                      if (b) {
                        const r = b.getBoundingClientRect();
                        if (r.width > 0 && r.height > 0) { b.click(); adSkipped = true; break; }
                      }
                    }
                    const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
                    const adShowing = !!document.querySelector('.ad-showing, .ad-interrupting');
                    return {
                      adSkipped,
                      adShowing,
                      time: v ? (v.currentTime || 0) : -1,
                      paused: v ? v.paused : true
                    };
                    """,
                ) or {}
                if state.get("adSkipped"):
                    self._ads_skipped += 1
                    continue
                if state.get("adShowing") or state.get("paused") or not vid:
                    continue
                cur_t = float(state.get("time", -1))
                if cur_t < 0:
                    continue
                segs = _fetch_sponsorblock_segments(vid)
                for seg in segs:
                    if seg["action"] == "skip" and seg["start"] <= cur_t < (seg["end"] - 0.8):
                        _cdp_eval(
                            tab,
                            f"const v=document.querySelector('video.html5-main-video')||document.querySelector('video');"
                            f"if(v){{v.currentTime={json.dumps(seg['end'])};}} return true;",
                        )
                        self._sponsors_skipped += 1
                        break
            except Exception:
                continue


_AUTO_GUARD = _AutoGuard()


# ─────────────────────────────────────────────────────────────────────────────
# Layer 2: Transcript Intelligence (v1.x + legacy v0.x compatible)
# ─────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class _TranscriptSnippet:
    start: float
    duration: float
    text: str


def _preferred_transcript_langs() -> list[str]:
    raw = os.environ.get("YOUTUBE_TRANSCRIPT_LANGS", "").strip()
    if raw:
        return [c.strip() for c in raw.split(",") if c.strip()]
    return ["en", "en-US", "en-GB"]


def _fetch_transcript_snippets(video_id: str) -> list[_TranscriptSnippet]:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi  # type: ignore[import-not-found]
    except ImportError:
        return []

    pref_langs = _preferred_transcript_langs()
    raw_items: Any = None

    # Support youtube-transcript-api >= 1.0 instance API first
    try:
        api = YouTubeTranscriptApi()
        if hasattr(api, "list"):
            tlist = api.list(video_id)
            chosen = None
            try:
                chosen = tlist.find_transcript(pref_langs)
            except Exception:
                chosen = next(iter(tlist), None)
            if chosen is not None:
                raw_items = chosen.fetch()
        elif hasattr(api, "fetch"):
            raw_items = api.fetch(video_id)
    except Exception:
        raw_items = None

    # Fallback to legacy youtube-transcript-api 0.x static API
    if raw_items is None:
        try:
            if hasattr(YouTubeTranscriptApi, "list_transcripts"):
                tlist = YouTubeTranscriptApi.list_transcripts(video_id)
                chosen = None
                try:
                    chosen = tlist.find_transcript(pref_langs)
                except Exception:
                    chosen = next(iter(tlist), None)
                if chosen is not None:
                    raw_items = chosen.fetch()
            elif hasattr(YouTubeTranscriptApi, "get_transcript"):
                raw_items = YouTubeTranscriptApi.get_transcript(video_id)
        except Exception:
            raw_items = None

    if not raw_items:
        return []

    out: list[_TranscriptSnippet] = []
    for item in raw_items:
        if isinstance(item, dict):
            txt = str(item.get("text") or "").replace("\n", " ").strip()
            start = float(item.get("start") or 0.0)
            dur = float(item.get("duration") or 0.0)
        else:
            txt = str(getattr(item, "text", "") or "").replace("\n", " ").strip()
            start = float(getattr(item, "start", 0.0) or 0.0)
            dur = float(getattr(item, "duration", 0.0) or 0.0)
        if txt:
            out.append(_TranscriptSnippet(start=start, duration=dur, text=txt))
    return out


def _find_topic_timestamp(snippets: list[_TranscriptSnippet], topic: str) -> Optional[tuple[float, str, float]]:
    """Locate the tightest highest-scoring transcript window for `topic` -> (start_sec, excerpt, score)."""
    if not snippets or not topic:
        return None
    q_norm = " ".join(re.findall(r"\w+", topic.lower(), re.UNICODE))
    q_words = [w for w in q_norm.split() if len(w) >= 2]
    if not q_words:
        return None

    best_rank = (-1.0, 0)
    best_score = 0.0
    best_start = 0.0
    best_excerpt = ""

    # Prefer tighter windows (size 1, then 2, then 3) so timestamps pinpoint the exact snippet
    for win_size in (1, 2, 3):
        for i in range(len(snippets)):
            window = snippets[i : i + win_size]
            joined = " ".join(s.text for s in window)
            j_low = joined.lower()
            if q_norm in j_low:
                score = 1.0
            else:
                t_words = re.findall(r"\w+", j_low, re.UNICODE)
                if not t_words:
                    continue
                hits = 0.0
                for qw in q_words:
                    if qw in j_low:
                        hits += 1.0
                    else:
                        hits += max((difflib.SequenceMatcher(None, qw, tw).ratio() for tw in t_words), default=0.0)
                score = hits / len(q_words)
            rank = (round(score, 4), -win_size)
            if rank > best_rank:
                best_rank = rank
                best_score = score
                best_start = window[0].start
                best_excerpt = joined[:180]

    if best_score < 0.62:
        return None
    return best_start, best_excerpt, round(best_score, 2)


# ─────────────────────────────────────────────────────────────────────────────
# Layer 3: Open-Ended Autonomous Agent (`browser-use` 1.x / 0.x over CDP)
# ─────────────────────────────────────────────────────────────────────────────
def _resolve_llm_credentials() -> tuple[Optional[str], Optional[str]]:
    """Resolve (provider, api_key) from environment variables or local config JSON files."""
    env_candidates = (
        ("gemini", ("GEMINI_API_KEY", "GOOGLE_API_KEY")),
        ("openai", ("OPENAI_API_KEY",)),
        ("groq", ("GROQ_API_KEY",)),
    )
    for vendor, vars_ in env_candidates:
        for var in vars_:
            val = os.environ.get(var, "").strip()
            if len(val) > 15:
                return vendor, val

    cfg_dir = Path(__file__).resolve().parent.parent / "config"
    if cfg_dir.is_dir():
        cfg_files = sorted(cfg_dir.glob("*key*.json"))
        for cfg in cfg_files:
            try:
                data = json.loads(cfg.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            for vendor, key_names in (
                ("gemini", ("gemini_api_key", "GEMINI_API_KEY", "gemini_api_keys", "gemini_keys", "GOOGLE_API_KEY")),
                ("openai", ("openai_api_key", "OPENAI_API_KEY")),
                ("groq", ("groq_api_key", "GROQ_API_KEY")),
            ):
                for kn in key_names:
                    val = data.get(kn)
                    if isinstance(val, str) and len(val.strip()) > 15:
                        return vendor, val.strip()
                    if isinstance(val, list) and val and isinstance(val[0], str) and len(val[0].strip()) > 15:
                        return vendor, val[0].strip()
    return None, None


def _run_autonomous_agent(port: int, task: str, max_steps: int = 12) -> str:
    clean_task = (task or "").strip()
    if not clean_task:
        return "Provide a 'task' description for autonomous YouTube execution."

    os.environ["ANONYMIZED_TELEMETRY"] = "false"
    try:
        import browser_use  # type: ignore[import-not-found]
        from browser_use import Agent  # type: ignore[import-not-found]
    except ImportError as exc:
        return f"Layer 3 autonomous mode requires 'browser-use' (pip install browser-use). Details: {exc}"

    vendor, api_key = _resolve_llm_credentials()
    if not vendor or not api_key:
        return "No LLM API key found for autonomous mode (set GEMINI_API_KEY, OPENAI_API_KEY, or GROQ_API_KEY)."

    model_override = os.environ.get("YOUTUBE_AUTONOMOUS_MODEL", "").strip()
    llm: Any = None
    try:
        if vendor == "gemini":
            os.environ.setdefault("GEMINI_API_KEY", api_key)
            os.environ.setdefault("GOOGLE_API_KEY", api_key)
            from browser_use.llm import ChatGoogle  # type: ignore[import-not-found]
            llm = ChatGoogle(model=model_override or "gemini-flash-lite-latest", api_key=api_key)
        elif vendor == "openai":
            os.environ.setdefault("OPENAI_API_KEY", api_key)
            from browser_use.llm import ChatOpenAI  # type: ignore[import-not-found]
            llm = ChatOpenAI(model=model_override or "gpt-4o-mini", api_key=api_key)
        else:
            from browser_use.llm import ChatGroq  # type: ignore[import-not-found]
            llm = ChatGroq(model=model_override or "llama-3.3-70b-versatile", api_key=api_key)
    except Exception as exc:
        return f"Failed to initialize browser-use LLM ({vendor}): {exc}"

    cdp_url = f"http://127.0.0.1:{port}"
    scoped_task = (
        "Operate only within YouTube (https://www.youtube.com). "
        "Do not sign out or modify account security settings. "
        "Complete the following request concisely and stop once verified:\n"
        f"{clean_task}"
    )

    async def _exec() -> str:
        if hasattr(browser_use, "Browser"):
            BrowserCls = browser_use.Browser
            try:
                browser = BrowserCls(
                    cdp_url=cdp_url,
                    keep_alive=True,
                    allowed_domains=["youtube.com", "*.youtube.com", "youtu.be"],
                )
            except TypeError:
                browser = BrowserCls(cdp_url=cdp_url, keep_alive=True)

            try:
                agent = Agent(
                    task=scoped_task,
                    llm=llm,
                    browser=browser,
                    use_vision=False,
                    mode="ultrafast",
                    judge=False,
                    highlight_actions=False,
                )
            except TypeError:
                agent = Agent(task=scoped_task, llm=llm, browser=browser, use_vision=False)
        else:
            BrowserSession = getattr(browser_use, "BrowserSession")
            session = BrowserSession(cdp_url=cdp_url, keep_alive=True)
            agent = Agent(task=scoped_task, llm=llm, browser_session=session, use_vision=False)

        try:
            result = await agent.run(max_steps=max(2, min(25, int(max_steps))))
        except TypeError:
            result = await agent.run()

        if hasattr(result, "final_result") and callable(result.final_result):
            out = result.final_result()
            if out:
                return str(out)
        return str(result)

    try:
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        if running_loop and running_loop.is_running():
            box: dict[str, Any] = {}
            def _runner() -> None:
                try:
                    box["res"] = asyncio.run(_exec())
                except Exception as err:
                    box["err"] = err
            th = threading.Thread(target=_runner, daemon=True)
            th.start()
            th.join(timeout=120.0)
            if "err" in box:
                raise box["err"]
            return str(box.get("res") or "Autonomous task timed out.")
        return asyncio.run(_exec())
    except Exception as exc:
        return f"Autonomous YouTube task failed: {exc}"


# ─────────────────────────────────────────────────────────────────────────────
# Layer 1: Deterministic CDP + `#movie_player` Execution Engine
# ─────────────────────────────────────────────────────────────────────────────
_JS_COLLECT_VIDEOS = r"""
const isVisible = (el) => {
  if (!el) return false;
  const r = el.getBoundingClientRect();
  const st = window.getComputedStyle(el);
  return r.width > 20 && r.height > 10 && st.visibility !== 'hidden' && st.display !== 'none';
};
const curUrl = window.location.href;
const curVid = (curUrl.match(/[?&]v=([^&]+)/) || [])[1] || '';
const seen = new Set();
const items = [];
const selectors = [
  'ytd-video-renderer a#video-title',
  'ytd-rich-item-renderer a#video-title-link',
  'ytd-compact-video-renderer a#thumbnail, ytd-compact-video-renderer a.yt-simple-endpoint',
  'yt-lockup-view-model a[href*="/watch?v="]',
  'ytd-playlist-panel-video-renderer a#wc-endpoint',
  'a#video-title[href*="/watch"]',
  'a[href*="/watch?v="]'
];
for (const sel of selectors) {
  for (const a of document.querySelectorAll(sel)) {
    const href = a.href || a.getAttribute('href') || '';
    if (!href.includes('/watch?v=') && !href.includes('/shorts/')) continue;
    const vid = (href.match(/[?&]v=([^&]+)/) || href.match(/\/shorts\/([^?&/]+)/) || [])[1] || href;
    if (!vid || (curVid && vid === curVid)) continue;
    if (!isVisible(a)) continue;
    const card = a.closest('ytd-video-renderer, ytd-compact-video-renderer, ytd-rich-item-renderer, yt-lockup-view-model, ytd-playlist-panel-video-renderer') || a;
    if (card.closest('ytd-ad-slot-renderer, ytd-promoted-video-renderer, ytd-promoted-sparkles-web-renderer')) continue;
    let title = (a.getAttribute('title') || a.getAttribute('aria-label') || '').trim();
    if (!title || title.length < 3) {
      const tEl = card.querySelector('#video-title, h3, .yt-lockup-metadata-view-model__title, span#video-title');
      title = ((tEl && (tEl.getAttribute('title') || tEl.innerText)) || a.innerText || '').trim();
    }
    title = title.replace(/\s+/g, ' ').trim();
    if (!title || title.length < 2) continue;
    if (seen.has(vid)) continue;
    seen.add(vid);
    items.push({ vid, href, title: title.slice(0, 140), el: a });
    if (items.length >= 25) break;
  }
  if (items.length >= 15) break;
}
"""

_JS_COLLECT_CHAPTERS = r"""
const chapters = [];
const seen = new Set();
const parseTs = (s) => {
  const m = String(s || '').trim().match(/^(\d+):(\d{2})(?::(\d{2}))?$/);
  if (!m) return null;
  if (m[3] !== undefined) return Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]);
  return Number(m[1]) * 60 + Number(m[2]);
};
for (const item of document.querySelectorAll('ytd-macro-markers-list-item-renderer')) {
  const titleEl = item.querySelector('h4.macro-markers, #details h4');
  const timeEl = item.querySelector('#time');
  const t = parseTs(timeEl && timeEl.innerText);
  const title = (titleEl && titleEl.innerText || '').trim();
  if (t !== null && title && !seen.has(t)) {
    seen.add(t);
    chapters.push({ start: t, title: title.slice(0, 100) });
  }
}
if (!chapters.length) {
  for (const a of document.querySelectorAll('#description a[href*="&t="], #description a[href*="?t="]')) {
    const t = parseTs(a.innerText);
    if (t === null || seen.has(t)) continue;
    const parentText = (a.parentElement && a.parentElement.innerText || '').split('\n')[0];
    const title = parentText.replace(a.innerText, '').replace(/^[\s\-–—:]+/, '').trim();
    if (title) {
      seen.add(t);
      chapters.push({ start: t, title: title.slice(0, 100) });
    }
  }
}
chapters.sort((a, b) => a.start - b.start);
return chapters;
"""


def _run_cdp(port: int, action: str, p: dict[str, Any]) -> str:
    if action == "autonomous":
        return _run_autonomous_agent(
            port=port,
            task=str(p.get("task") or p.get("query") or ""),
            max_steps=int(p.get("max_steps") or 12),
        )

    tab = _pick_youtube_tab(port)

    if action == "search":
        q = str(p.get("query") or p.get("text") or "").strip()
        if not q:
            return "Search query is required."
        search_url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q)
        if tab is None:
            tab = _cdp_open_new_tab(port, search_url)
            if not tab:
                return f"Failed to open a YouTube tab on CDP port {port}."
        else:
            _cdp_navigate(tab, search_url, bring_to_front=True)

        videos: list[dict[str, Any]] = []
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline:
            time.sleep(0.35)
            try:
                videos = _cdp_eval(
                    tab,
                    _JS_COLLECT_VIDEOS + "\nreturn items.map((x, i) => ({index: i+1, title: x.title, href: x.href}));",
                ) or []
                if videos:
                    break
            except Exception:
                pass

        if p.get("play_first") and videos:
            click_res = _cdp_eval(
                tab,
                _JS_COLLECT_VIDEOS
                + "\nif (!items.length) return {ok:false};"
                + "\nitems[0].el.scrollIntoView({block:'center'});"
                + "\nitems[0].el.click();"
                + "\nreturn {ok:true, title: items[0].title};",
                bring_to_front=True,
            ) or {}
            if click_res.get("ok"):
                return f"Searched '{q}' and opened #1: {click_res.get('title')}"

        if videos:
            top = "; ".join(f"{v['index']}. {v['title'][:55]}" for v in videos[:4])
            return f"Search results open for '{q}'. Top matches: {top}"
        return f"Opened YouTube search page for '{q}'."

    if tab is None:
        return f"No YouTube tab found on Chrome CDP port {port}."

    if action == "list_videos":
        videos = _cdp_eval(
            tab,
            _JS_COLLECT_VIDEOS + "\nreturn items.slice(0, 12).map((x, i) => ({index: i+1, title: x.title}));",
        ) or []
        if not videos:
            return "No clickable videos detected on the active YouTube tab."
        return "Visible videos:\n" + "\n".join(f"{v['index']}. {v['title']}" for v in videos)

    if action == "click_video":
        idx = p.get("index")
        title_q = str(p.get("query") or p.get("target") or p.get("title") or "").strip()
        if idx is None and title_q:
            parsed_ord = _parse_ordinal_query(title_q)
            if parsed_ord is not None:
                idx = parsed_ord
                title_q = ""

        videos = _cdp_eval(
            tab,
            _JS_COLLECT_VIDEOS + "\nreturn items.map((x, i) => ({index: i+1, vid: x.vid, title: x.title, href: x.href}));",
        ) or []
        if not videos:
            return "No clickable videos found on the current YouTube page."

        chosen = None
        if title_q:
            ranked = sorted(
                ((_score_text_match(title_q, v["title"]), v) for v in videos),
                key=lambda x: x[0],
                reverse=True,
            )
            if ranked[0][0] >= 0.45:
                chosen = ranked[0][1]
            else:
                sample = "; ".join(f"{v['index']}. {v['title'][:45]}" for v in videos[:5])
                return f"No visible video matched '{title_q}'. Available: {sample}"
        else:
            want_i = int(idx) if idx is not None else 1
            if want_i < 1 or want_i > len(videos):
                return f"Video index {want_i} out of range (visible: {len(videos)})."
            chosen = videos[want_i - 1]

        res = _cdp_eval(
            tab,
            _JS_COLLECT_VIDEOS
            + f"\nconst target = items.find(x => x.vid === {json.dumps(chosen['vid'])});"
            + "\nif (target && target.el) {"
            + "\n  target.el.scrollIntoView({behavior:'instant', block:'center'});"
            + "\n  target.el.click();"
            + "\n  return {ok:true, title: target.title};"
            + "\n}"
            + f"\nwindow.location.href = {json.dumps(chosen['href'])};"
            + f"\nreturn {{ok:true, title: {json.dumps(chosen['title'])}}};",
            bring_to_front=True,
        ) or {}
        if res.get("ok"):
            return f"Opened video #{chosen['index']}: {res.get('title')}"
        return "Failed to open the target video."

    if action == "skip_ad":
        res = _cdp_eval(
            tab,
            r"""
            const sleep = (ms) => new Promise(r => setTimeout(r, ms));
            const sels = [
              'button.ytp-skip-ad-button',
              'button.ytp-ad-skip-button',
              'button.ytp-ad-skip-button-modern',
              'button[id^="skip-button"]',
              '.ytp-ad-skip-button-container button',
              'button[aria-label*="Skip" i]'
            ];
            for (let attempt = 0; attempt < 9; attempt++) {
              for (const s of sels) {
                const btn = document.querySelector(s);
                if (btn) {
                  const r = btn.getBoundingClientRect();
                  if (r.width > 0 && r.height > 0) {
                    btn.click();
                    return {status: 'skipped'};
                  }
                }
              }
              const adPlaying = !!document.querySelector('.ad-showing, .ad-interrupting');
              if (!adPlaying) return {status: 'no_ad'};
              await sleep(400);
            }
            const prev = document.querySelector('.ytp-ad-preview-text, .ytp-preview-ad__text');
            return {status: 'ad_waiting', text: (prev && prev.innerText || '').trim()};
            """,
        ) or {}
        st = res.get("status")
        if st == "skipped":
            return "Ad skipped."
        if st == "ad_waiting":
            extra = f" ({res.get('text')})" if res.get("text") else ""
            return f"Ad is active, skip control not yet clickable{extra}."
        return "No ad is currently active."

    if action == "skip_sponsor":
        vid = _extract_video_id(str(tab.get("url") or ""))
        if not vid:
            return "Not on a YouTube video watch page."
        segs = _fetch_sponsorblock_segments(vid)
        if not segs:
            return "No SponsorBlock segments found for this video."
        cur = _cdp_eval(
            tab,
            "const v=document.querySelector('video.html5-main-video')||document.querySelector('video');"
            "return v ? {ok:true, time: v.currentTime||0} : {ok:false};",
        ) or {}
        if not cur.get("ok"):
            return "No active video element found."
        now_t = float(cur["time"])
        for seg in segs:
            if seg["start"] <= now_t < seg["end"]:
                _cdp_eval(
                    tab,
                    f"const v=document.querySelector('video.html5-main-video')||document.querySelector('video');"
                    f"if(v) v.currentTime = {json.dumps(seg['end'])}; return true;",
                )
                return f"Skipped '{seg['category']}' segment ({_fmt_time(seg['start'])} -> {_fmt_time(seg['end'])})."
        upcoming = [s for s in segs if s["start"] > now_t]
        if upcoming:
            nxt = upcoming[0]
            return f"Not inside a sponsor segment now. Next '{nxt['category']}' at {_fmt_time(nxt['start'])}-{_fmt_time(nxt['end'])}."
        return f"Found {len(segs)} SponsorBlock segment(s), all already passed."

    if action in ("play", "pause", "toggle"):
        res = _cdp_eval(
            tab,
            f"""
            const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
            if (!v) return {{ok: false, err: 'No video player on this page'}};
            const act = {json.dumps(action)};
            if (act === 'play') await v.play();
            else if (act === 'pause') v.pause();
            else if (v.paused) await v.play();
            else v.pause();
            return {{ok: true, paused: v.paused, time: v.currentTime}};
            """,
        ) or {}
        if not res.get("ok"):
            return str(res.get("err") or "No video player found.")
        return f"Playback {'paused' if res.get('paused') else 'playing'} at {_fmt_time(res.get('time', 0))}."

    if action in ("set_speed", "speed_up", "speed_down"):
        speed_val = p.get("speed")
        steps = max(1, min(10, int(p.get("steps") or 1)))
        res = _cdp_eval(
            tab,
            f"""
            const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
            if (!v) return {{ok: false, err: 'No video player on this page'}};
            const act = {json.dumps(action)};
            let target = v.playbackRate;
            if (act === 'set_speed') target = Number({json.dumps(speed_val if speed_val is not None else 1.0)});
            else if (act === 'speed_up') target = v.playbackRate + (0.25 * {steps});
            else target = v.playbackRate - (0.25 * {steps});
            target = Math.max(0.25, Math.min(4.0, Math.round(target * 100) / 100));
            v.playbackRate = target;
            return {{ok: true, rate: v.playbackRate}};
            """,
        ) or {}
        if not res.get("ok"):
            return str(res.get("err") or "No video player found.")
        return f"Playback speed set to {res.get('rate')}x."

    if action == "set_quality":
        raw_q = str(p.get("quality") or p.get("query") or "auto").strip().lower()
        q_code = _QUALITY_MAP.get(raw_q)
        if not q_code:
            return f"Unsupported quality '{raw_q}'. Use: auto, 2160p, 1440p, 1080p, 720p, 480p, 360p, 240p, 144p."
        res = _cdp_eval(
            tab,
            f"""
            const mp = document.getElementById('movie_player');
            if (!mp || typeof mp.setPlaybackQualityRange !== 'function') {{
              return {{ok: false, err: 'YouTube #movie_player API unavailable on this page.'}};
            }}
            const avail = typeof mp.getAvailableQualityLevels === 'function' ? mp.getAvailableQualityLevels() : [];
            const want = {json.dumps(q_code)};
            let chosen = want;
            if (want !== 'auto' && avail.length && !avail.includes(want)) {{
              const order = ['hd2160','hd1440','hd1080','hd720','large','medium','small','tiny'];
              const wi = order.indexOf(want);
              const lower = order.slice(wi).find(x => avail.includes(x));
              chosen = lower || avail[0];
            }}
            mp.setPlaybackQualityRange(chosen, chosen);
            if (typeof mp.setPlaybackQuality === 'function') mp.setPlaybackQuality(chosen);
            return {{ok: true, chosen, requested: want, avail}};
            """,
        ) or {}
        if not res.get("ok"):
            return str(res.get("err") or "Failed to change quality.")
        return f"Video quality set to '{res['chosen']}' (available: {', '.join(res.get('avail') or [])})."

    if action == "chapters":
        chaps = _cdp_eval(tab, _JS_COLLECT_CHAPTERS) or []
        if not chaps:
            return "No chapters found on this video."
        return "Chapters:\n" + "\n".join(
            f"{i}. [{_fmt_time(c['start'])}] {c['title']}" for i, c in enumerate(chaps[:25], 1)
        )

    if action == "jump_chapter":
        chaps = _cdp_eval(tab, _JS_COLLECT_CHAPTERS) or []
        if not chaps:
            return "No chapters available on this video."
        idx = p.get("index")
        q = str(p.get("query") or "").strip()
        target = None
        if q:
            ranked = sorted(((_score_text_match(q, c["title"]), c) for c in chaps), key=lambda x: x[0], reverse=True)
            if ranked[0][0] >= 0.45:
                target = ranked[0][1]
            else:
                return f"No chapter matched '{q}'."
        else:
            want_i = int(idx) if idx is not None else 1
            if want_i < 1 or want_i > len(chaps):
                return f"Chapter index {want_i} out of range (total: {len(chaps)})."
            target = chaps[want_i - 1]
        _cdp_eval(
            tab,
            f"const v=document.querySelector('video.html5-main-video')||document.querySelector('video');"
            f"if(v) v.currentTime = {json.dumps(target['start'])}; return true;",
        )
        return f"Jumped to chapter [{_fmt_time(target['start'])}] {target['title']}."

    if action == "loop":
        res = _cdp_eval(
            tab,
            "const v=document.querySelector('video.html5-main-video')||document.querySelector('video');"
            "if(!v) return {ok:false}; v.loop = !v.loop; return {ok:true, loop:v.loop};",
        ) or {}
        if not res.get("ok"):
            return "No video player found."
        return f"Single-video loop {'enabled' if res['loop'] else 'disabled'}."

    if action == "ab_loop":
        if p.get("clear"):
            _cdp_eval(
                tab,
                "const v=document.querySelector('video.html5-main-video')||document.querySelector('video');"
                "if(v && window.__ytAbLoopFn){v.removeEventListener('timeupdate', window.__ytAbLoopFn); delete window.__ytAbLoopFn;}"
                "return true;",
            )
            return "A-B repeat loop cleared."
        t_start = _parse_timestamp(p.get("start"))
        t_end = _parse_timestamp(p.get("end"))
        if t_start is None or t_end is None or t_end <= t_start:
            return "Specify valid 'start' and 'end' timestamps (with end > start), or pass clear=true."
        res = _cdp_eval(
            tab,
            f"""
            const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
            if (!v) return {{ok:false}};
            if (window.__ytAbLoopFn) v.removeEventListener('timeupdate', window.__ytAbLoopFn);
            const a = {json.dumps(t_start)}, b = {json.dumps(t_end)};
            window.__ytAbLoopFn = () => {{ if (v.currentTime >= b || v.currentTime < a - 0.5) v.currentTime = a; }};
            v.addEventListener('timeupdate', window.__ytAbLoopFn);
            v.currentTime = a;
            return {{ok:true}};
            """,
        ) or {}
        if not res.get("ok"):
            return "No video player found."
        return f"A-B repeat loop active: {_fmt_time(t_start)} -> {_fmt_time(t_end)}."

    if action == "transcript_jump":
        topic = str(p.get("query") or p.get("text") or "").strip()
        if not topic:
            return "Specify a 'query' topic to locate in the video transcript."
        vid = _extract_video_id(str(tab.get("url") or ""))
        if not vid:
            return "Not on a YouTube video watch page."
        snippets = _fetch_transcript_snippets(vid)
        if not snippets:
            return "Transcript is unavailable for this video."
        hit = _find_topic_timestamp(snippets, topic)
        if not hit:
            return f"Topic '{topic}' was not found in this video's transcript."
        ts, excerpt, score = hit
        _cdp_eval(
            tab,
            f"const v=document.querySelector('video.html5-main-video')||document.querySelector('video');"
            f"if(v) v.currentTime = {json.dumps(max(0.0, ts - 1.5))}; return true;",
        )
        return f"Jumped to {_fmt_time(ts)} (match={score}): \"{excerpt}\""

    if action == "transcript_context":
        vid = _extract_video_id(str(tab.get("url") or ""))
        if not vid:
            return "Not on a YouTube video watch page."
        cur = _cdp_eval(
            tab,
            "const v=document.querySelector('video.html5-main-video')||document.querySelector('video');"
            "return v ? {ok:true, time: v.currentTime||0} : {ok:false};",
        ) or {}
        if not cur.get("ok"):
            return "No video player found."
        now_t = float(cur["time"])
        win_sec = max(15.0, min(600.0, float(p.get("seconds") or 120.0)))
        snippets = _fetch_transcript_snippets(vid)
        if not snippets:
            return "Transcript is unavailable for this video."
        slice_snips = [s for s in snippets if (now_t - win_sec) <= s.start <= (now_t + 3.0)]
        if not slice_snips:
            return f"No transcript text found between {_fmt_time(max(0.0, now_t - win_sec))} and {_fmt_time(now_t)}."
        text = " ".join(s.text for s in slice_snips)[:1800]
        return f"Transcript [{_fmt_time(max(0.0, now_t - win_sec))} - {_fmt_time(now_t)}]: {text}"

    if action in ("seek_forward", "seek_backward", "seek_to", "restart"):
        secs = _parse_timestamp(p.get("seconds"))
        mins = _parse_timestamp(p.get("minutes"))
        ts = _parse_timestamp(p.get("timestamp"))
        pct = p.get("percent")
        if action == "restart":
            mode, val = "abs", 0.0
        elif action in ("seek_forward", "seek_backward"):
            delta = (float(mins) * 60.0 if mins is not None else 0.0) + (float(secs) if secs is not None else 0.0)
            if delta == 0.0:
                delta = 10.0
            mode, val = "rel", (delta if action == "seek_forward" else -delta)
        else:
            if ts is not None:
                mode, val = "abs", float(ts)
            elif mins is not None or secs is not None:
                mode, val = "abs", float(mins or 0.0) * 60.0 + float(secs or 0.0)
            elif pct is not None:
                mode, val = "pct", max(0.0, min(100.0, float(pct)))
            else:
                return "Specify seconds, minutes, timestamp, or percent to seek."

        res = _cdp_eval(
            tab,
            f"""
            const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
            if (!v) return {{ok: false, err: 'No video player on this page'}};
            const before = v.currentTime || 0;
            const dur = Number.isFinite(v.duration) ? v.duration : 0;
            const mode = {json.dumps(mode)};
            const val = Number({json.dumps(val)});
            let target = mode === 'rel' ? before + val : (mode === 'pct' && dur > 0 ? (val / 100.0) * dur : val);
            let clamped = false;
            if (dur > 0 && target >= dur) {{ target = Math.max(0, dur - 1); clamped = true; }}
            if (target < 0) target = 0;
            v.currentTime = target;
            return {{ok: true, before, after: v.currentTime, dur, clamped}};
            """,
        ) or {}
        if not res.get("ok"):
            return str(res.get("err") or "No video player found.")
        note = " (end of video)" if res.get("clamped") else ""
        return f"Seeked {_fmt_time(res['before'])} -> {_fmt_time(res['after'])} / {_fmt_time(res['dur'])}{note}."

    if action in ("volume_up", "volume_down", "set_volume", "mute", "unmute"):
        vol_param = p.get("volume")
        steps = max(1, min(20, int(p.get("steps") or 2)))
        res = _cdp_eval(
            tab,
            f"""
            const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
            if (!v) return {{ok: false, err: 'No video player on this page'}};
            const act = {json.dumps(action)};
            if (act === 'mute') v.muted = true;
            else if (act === 'unmute') v.muted = false;
            else if (act === 'set_volume') {{
              const pct = Math.max(0, Math.min(100, Number({json.dumps(vol_param if vol_param is not None else 50)})));
              v.muted = (pct === 0);
              v.volume = pct / 100.0;
            }} else if (act === 'volume_up') {{
              v.muted = false;
              v.volume = Math.min(1.0, Math.round((v.volume + 0.05 * {steps}) * 100) / 100);
            }} else {{
              v.volume = Math.max(0.0, Math.round((v.volume - 0.05 * {steps}) * 100) / 100);
            }}
            return {{ok: true, vol: Math.round(v.volume * 100), muted: v.muted}};
            """,
        ) or {}
        if not res.get("ok"):
            return str(res.get("err") or "No video player found.")
        return f"Volume: {res['vol']}% ({'muted' if res['muted'] else 'unmuted'})."

    if action in ("next", "previous"):
        res = _cdp_eval(
            tab,
            f"""
            const act = {json.dumps(action)};
            if (act === 'next') {{
              const btn = document.querySelector('a.ytp-next-button');
              if (btn && btn.href) {{ btn.click(); return {{ok: true, msg: 'Switched to next video.'}}; }}
              const side = document.querySelector('ytd-compact-video-renderer a[href*="/watch?v="], yt-lockup-view-model a[href*="/watch?v="]');
              if (side) {{ side.click(); return {{ok: true, msg: 'Switched to next recommended video.'}}; }}
              return {{ok: false, msg: 'Next video control not found.'}};
            }}
            const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
            if (v && v.currentTime > 5) {{ v.currentTime = 0; return {{ok: true, msg: 'Restarted current video.'}}; }}
            const prev = document.querySelector('a.ytp-prev-button');
            if (prev && prev.href) {{ prev.click(); return {{ok: true, msg: 'Switched to previous video.'}}; }}
            window.history.back();
            return {{ok: true, msg: 'Navigated back.'}};
            """,
            bring_to_front=True,
        ) or {}
        return str(res.get("msg") or "Done.")

    if action in ("like", "dislike"):
        res = _cdp_eval(
            tab,
            f"""
            const isLike = {json.dumps(action == 'like')};
            const sels = isLike
              ? ['like-button-view-model button', '#top-level-buttons-computed button[aria-label*="like this video" i]']
              : ['dislike-button-view-model button', '#top-level-buttons-computed button[aria-label*="Dislike" i]'];
            let btn = null;
            for (const s of sels) {{ btn = document.querySelector(s); if (btn) break; }}
            if (!btn) return {{ok: false, msg: 'Reaction button not found.'}};
            const pressed = btn.getAttribute('aria-pressed') === 'true';
            btn.scrollIntoView({{block: 'center'}});
            btn.click();
            return {{ok: true, wasPressed: pressed}};
            """,
        ) or {}
        if not res.get("ok"):
            return str(res.get("msg"))
        return f"Toggled {action} (state: {'off' if res.get('wasPressed') else 'on'})."

    if action == "subscribe":
        res = _cdp_eval(
            tab,
            r"""
            const btn = document.querySelector('#above-the-fold #subscribe-button button, ytd-subscribe-button-renderer button, #owner #subscribe-button button');
            if (!btn) return {ok: false, msg: 'Subscribe button not found.'};
            const before = (btn.innerText || btn.getAttribute('aria-label') || '').trim();
            btn.scrollIntoView({block: 'center'});
            btn.click();
            return {ok: true, before};
            """,
        ) or {}
        if not res.get("ok"):
            return str(res.get("msg"))
        return f"Clicked subscribe control (previous state: '{res.get('before')}')."

    if action == "save_watch_later":
        res = _cdp_eval(
            tab,
            r"""
            const sleep = (ms) => new Promise(r => setTimeout(r, ms));
            const saveBtn = document.querySelector('button[aria-label*="Save to playlist" i], ytd-menu-renderer button[aria-label*="Save" i]');
            if (!saveBtn) return {ok: false, msg: 'Save button not found (ensure you are signed in on a watch page).'};
            saveBtn.scrollIntoView({block: 'center'});
            saveBtn.click();
            await sleep(600);
            const items = Array.from(document.querySelectorAll('ytd-playlist-add-to-option-renderer, tp-yt-paper-checkbox'));
            const wl = items.find(el => /watch later/i.test(el.innerText || ''));
            if (!wl) return {ok: false, msg: 'Watch Later option not found in playlist menu.'};
            wl.click();
            await sleep(250);
            document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
            return {ok: true, msg: 'Toggled Watch Later playlist.'};
            """,
        ) or {}
        return str(res.get("msg") or "Watch Later action finished.")

    if action in ("share", "copy_link"):
        url = str(tab.get("url") or "")
        copied = _copy_to_clipboard(url)
        return f"Copied URL to clipboard: {url}" if copied else f"Current URL: {url}"

    if action == "comment":
        comment_text = str(p.get("text") or p.get("query") or "").strip()
        if not comment_text:
            return "Comment text is required."
        res = _cdp_eval(
            tab,
            f"""
            const txt = {json.dumps(comment_text)};
            const sleep = (ms) => new Promise(r => setTimeout(r, ms));
            window.scrollBy(0, 550);
            let ph = null;
            for (let i = 0; i < 16; i++) {{
              ph = document.querySelector('#simplebox-placeholder, #placeholder-area');
              if (ph) break;
              window.scrollBy(0, 250);
              await sleep(250);
            }}
            if (!ph) return {{ok: false, msg: 'Comment section not found (ensure video page and sign-in).'}};
            ph.scrollIntoView({{block: 'center'}});
            ph.click();
            await sleep(400);
            const box = document.querySelector('#contenteditable-root[contenteditable="true"], ytd-commentbox #contenteditable-root');
            if (!box) return {{ok: false, msg: 'Comment input did not open.'}};
            box.focus();
            document.execCommand('insertText', false, txt);
            if (!box.innerText || !box.innerText.trim()) {{
              box.textContent = txt;
              box.dispatchEvent(new InputEvent('input', {{bubbles: true, data: txt}}));
            }}
            await sleep(400);
            const submit = document.querySelector('#submit-button button, button[aria-label="Comment"]');
            if (!submit || submit.disabled) return {{ok: false, msg: 'Comment typed, submit button disabled.'}};
            submit.click();
            return {{ok: true, msg: 'Comment posted.'}};
            """,
            bring_to_front=True,
        ) or {}
        return str(res.get("msg") or "Comment action completed.")

    if action == "pip":
        res = _cdp_eval(
            tab,
            r"""
            const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
            if (!v) return {ok: false, msg: 'No video player found.'};
            if (document.pictureInPictureElement) {
              await document.exitPictureInPicture();
              return {ok: true, msg: 'Exited Picture-in-Picture.'};
            }
            await v.requestPictureInPicture();
            return {ok: true, msg: 'Entered Picture-in-Picture.'};
            """,
            bring_to_front=True,
        ) or {}
        return str(res.get("msg") or "Picture-in-Picture toggled.")

    if action in ("fullscreen", "theater_mode", "miniplayer", "captions"):
        sel = {
            "fullscreen": "button.ytp-fullscreen-button",
            "theater_mode": "button.ytp-size-button",
            "miniplayer": "button.ytp-miniplayer-button",
            "captions": "button.ytp-subtitles-button",
        }[action]
        res = _cdp_eval(
            tab,
            f"""
            const btn = document.querySelector({json.dumps(sel)});
            if (!btn) return {{ok: false, msg: 'Player control button not found.'}};
            btn.click();
            return {{ok: true, label: btn.getAttribute('aria-label') || btn.title || {json.dumps(action)}}};
            """,
            bring_to_front=(action == "fullscreen"),
        ) or {}
        if not res.get("ok"):
            return str(res.get("msg"))
        return f"Toggled {action.replace('_', ' ')} ({res.get('label')})."

    if action == "scroll":
        raw_act = str(p.get("action") or "").lower()
        direction = str(p.get("direction") or ("up" if "up" in raw_act else "down")).lower()
        dy = -650 if direction == "up" else 650
        _cdp_eval(tab, f"window.scrollBy({{top: {dy}, behavior: 'smooth'}}); return true;", bring_to_front=True)
        return f"Scrolled {direction}."

    if action == "status":
        res = _cdp_eval(
            tab,
            r"""
            const v = document.querySelector('video.html5-main-video') || document.querySelector('video');
            const mp = document.getElementById('movie_player');
            const titleEl = document.querySelector('h1.ytd-watch-metadata yt-formatted-string, h1.title, #title h1');
            const chEl = document.querySelector('#owner #channel-name a, ytd-channel-name a');
            const ad = !!document.querySelector('.ad-showing, .ad-interrupting');
            return {
              url: window.location.href,
              pageTitle: document.title,
              videoTitle: (titleEl && titleEl.innerText || document.title || '').trim(),
              channel: (chEl && chEl.innerText || '').trim(),
              hasVideo: !!v,
              paused: v ? v.paused : null,
              time: v ? v.currentTime : 0,
              dur: v && Number.isFinite(v.duration) ? v.duration : 0,
              rate: v ? v.playbackRate : 1,
              vol: v ? Math.round(v.volume * 100) : 0,
              muted: v ? v.muted : false,
              quality: (mp && typeof mp.getPlaybackQuality === 'function') ? mp.getPlaybackQuality() : '',
              ad
            };
            """,
        ) or {}
        if not res.get("hasVideo"):
            return f"YouTube tab active (CDP:{port}): {res.get('pageTitle')} | {res.get('url')} | {_AUTO_GUARD.status()}"
        st = "Paused" if res.get("paused") else "Playing"
        ad_txt = " | AD" if res.get("ad") else ""
        q_txt = f" | Q:{res['quality']}" if res.get("quality") else ""
        return (
            f"[{st}{ad_txt}] {res.get('videoTitle')} ({res.get('channel')}) | "
            f"{_fmt_time(res.get('time', 0))}/{_fmt_time(res.get('dur', 0))} | "
            f"{res.get('rate')}x{q_txt} | Vol:{res.get('vol')}%{' (muted)' if res.get('muted') else ''} | "
            f"CDP:{port} | {_AUTO_GUARD.status()}"
        )

    return f"Unsupported action: '{action}'."


# ─────────────────────────────────────────────────────────────────────────────
# Fallback Transport: Portless Hybrid Engine (Process-Filtered UIA + Shortcuts)
# ─────────────────────────────────────────────────────────────────────────────
_BROWSER_PROCESS_NAMES: frozenset[str] = frozenset({
    "chrome.exe", "msedge.exe", "brave.exe", "firefox.exe",
    "opera.exe", "vivaldi.exe", "arc.exe", "chromium.exe", "waterfox.exe",
})

_NON_BROWSER_TITLE_HINTS: tuple[str, ...] = (
    "cmd.exe", "powershell", "windows terminal", "visual studio code",
    "pycharm", "notepad", "sublime text", "cursor", "file explorer",
)

_UIA_NAV_IGNORE: frozenset[str] = frozenset({
    "home", "shorts", "subscriptions", "you", "history", "playlists",
    "your videos", "watch later", "liked videos", "downloads", "sign in",
    "skip navigation", "youtube home", "back", "settings", "report history",
    "help", "send feedback", "about", "press", "copyright", "contact us",
    "creators", "advertise", "developers", "terms", "privacy", "policy & safety",
    "how youtube works", "test new features", "show more", "show less", "all",
    "music", "gaming", "live", "news", "podcasts", "recently uploaded", "watched",
    "new to you", "explore", "trending", "shopping", "movies", "sports", "courses",
})


def _win_windll() -> Any:
    return getattr(ctypes, "windll", None) if sys.platform == "win32" else None


def _com_thread_init() -> bool:
    windll = _win_windll()
    if windll is None:
        return False
    try:
        # COINIT_MULTITHREADED = 0x0
        hr = windll.ole32.CoInitializeEx(None, 0x0)
        return hr in (0, 1)
    except Exception:
        return False


def _com_thread_uninit() -> None:
    windll = _win_windll()
    if windll is None:
        return
    try:
        windll.ole32.CoUninitialize()
    except Exception:
        pass


def _ensure_dpi_aware() -> None:
    windll = _win_windll()
    if windll is None:
        return
    try:
        windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _window_hwnd(win: Any) -> int:
    return int(getattr(win, "_hWnd", 0) or getattr(win, "hwnd", 0) or 0)


def _hwnd_process_name(hwnd: int) -> str:
    """Resolve the lowercase executable basename (e.g. 'chrome.exe') for a Win32 HWND."""
    windll = _win_windll()
    if windll is None or not hwnd:
        return ""
    try:
        pid = ctypes.c_ulong(0)
        windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        if not pid.value:
            return ""
        # PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = windll.kernel32.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return ""
        try:
            buf_len = ctypes.c_ulong(512)
            buf = ctypes.create_unicode_buffer(buf_len.value)
            if windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
                return Path(buf.value).name.lower()
        finally:
            windll.kernel32.CloseHandle(handle)
    except Exception:
        pass
    return ""


def _is_youtube_browser_window(win: Any) -> int:
    """Return priority score (>0) if `win` is a real browser showing YouTube, else 0."""
    title = (getattr(win, "title", "") or "").strip()
    if not title:
        return 0
    low = title.lower()
    if "youtube" not in low:
        return 0
    if any(bad in low for bad in _NON_BROWSER_TITLE_HINTS):
        return 0

    hwnd = _window_hwnd(win)
    proc = _hwnd_process_name(hwnd)
    if proc:
        if proc not in _BROWSER_PROCESS_NAMES:
            return 0
    else:
        # Cross-platform fallback when Win32 process lookup is unavailable
        browser_suffixes = ("chrome", "edge", "firefox", "brave", "opera", "vivaldi", "arc", "chromium")
        if not any(b in low for b in browser_suffixes):
            return 0

    # Higher score for canonical YouTube tab titles ("<Video> - YouTube - Google Chrome")
    is_minimized = bool(getattr(win, "isMinimized", False))
    score = 10
    if " - youtube" in low or low.startswith("youtube"):
        score += 20
    if not is_minimized:
        score += 5
    return score


def _find_youtube_window(foreground_only: bool = False):
    try:
        import pygetwindow as gw  # type: ignore[import-not-found]
    except ImportError:
        return None, "No Chrome CDP port is open and pygetwindow is not installed."
    _ensure_dpi_aware()
    if foreground_only:
        try:
            active = gw.getActiveWindow()
            if active and _is_youtube_browser_window(active) > 0:
                return active, None
            return None, "No browser window with YouTube is in the foreground."
        except Exception:
            return None, "Could not inspect active window."

    try:
        wins = gw.getAllWindows()
    except Exception as exc:
        return None, f"Could not enumerate desktop windows: {exc}"

    scored = [(_is_youtube_browser_window(w), w) for w in wins]
    matches = [item for item in scored if item[0] > 0]
    if not matches:
        return None, "No open browser window with a YouTube tab detected (and no Chrome CDP port is open)."
    matches.sort(key=lambda item: item[0], reverse=True)
    return matches[0][1], None


def _focus_youtube_window():
    target, err = _find_youtube_window(foreground_only=False)
    if err or target is None:
        return None, err
    try:
        if getattr(target, "isMinimized", False):
            target.restore()
            time.sleep(0.15)
        target.activate()
        time.sleep(0.15)
    except Exception:
        pass
    return target, None


def _uia_root(win: Any):
    hwnd = _window_hwnd(win)
    if not hwnd:
        return None
    try:
        from pywinauto import Desktop  # type: ignore[import-not-found]
        uia_win = Desktop(backend="uia").window(handle=hwnd)
        if uia_win.exists(timeout=0.6):
            return uia_win
    except Exception:
        pass
    return None


_UIA_NOISE_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Relative timestamps (e.g. "10 months ago", "3 weeks ago (edited)", "Streamed 2 days ago")
    re.compile(
        r"^(?:streamed\s+|premiered\s+|updated\s+)?\d+\s+"
        r"(?:sec(?:ond)?|min(?:ute)?|hour|hr|day|week|month|year)s?\s+ago"
        r"(?:\s*\(edited\))?$",
        re.I,
    ),
    # Numeric counters & durations (e.g. "1.2M views", "45K subscribers", "12:34", "1:05:22")
    re.compile(r"^[\d.,kmb\s]+(?:views|likes|dislikes|subscribers|watching|comments|videos|replies)?$", re.I),
    re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$"),
    re.compile(r"^\d+\s+(?:hours?|minutes?|seconds?)(?:,\s*\d+\s+(?:minutes?|seconds?))*$", re.I),
    # Comment / UI action links
    re.compile(r"^(?:view\s+\d+\s+repl(?:y|ies)|read\s+more|show\s+less|reply|share|save|download|clip|thanks|join|report)$", re.I),
)


def _uia_read_value(ctrl: Any) -> str:
    """Safely extract ValuePattern or LegacyIAccessible.Value from a UIA control."""
    try:
        v = str(ctrl.get_value() or "").strip()
        if v:
            return v
    except Exception:
        pass
    try:
        iv = getattr(ctrl, "iface_value", None)
        if iv is not None:
            v = str(getattr(iv, "CurrentValue", "") or "").strip()
            if v:
                return v
    except Exception:
        pass
    try:
        lp = ctrl.legacy_properties()
        if isinstance(lp, dict):
            v = str(lp.get("Value") or "").strip()
            if v:
                return v
    except Exception:
        pass
    return ""


def _normalize_browser_url(raw: str) -> str:
    val = (raw or "").strip()
    if not val or " " in val:
        return ""
    if val.startswith(("http://", "https://")):
        return val
    if "." in val and any(val.lower().startswith(p) for p in ("www.", "youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be")):
        return "https://" + val
    if "." in val and "/" in val:
        return "https://" + val
    return ""


def _uia_get_browser_url(win: Any) -> str:
    """Read the active tab URL directly from a Chromium/Edge/Firefox address bar via UIA."""
    uia_win = _uia_root(win)
    if uia_win is None:
        return ""

    # Fast path 1: native C++ UIA FindFirst against standard address-bar Edit titles
    try:
        spec = uia_win.child_window(
            control_type="Edit",
            title_re=r"(?i).*(address|search bar|url|location|omnibox).*",
            found_index=0,
        )
        if spec.exists(timeout=0.35):
            url = _normalize_browser_url(_uia_read_value(spec.wrapper_object()))
            if url:
                return url
    except Exception:
        pass

    # Fast path 2: bounded-depth Edit scan (depth=15 covers Chrome Views Omnibox hierarchy)
    deadline = time.monotonic() + 2.0
    fallback_url = ""
    try:
        for edit in uia_win.descendants(control_type="Edit", depth=15):
            if time.monotonic() > deadline:
                break
            try:
                name = (edit.window_text() or "").lower()
                val = _normalize_browser_url(_uia_read_value(edit))
                if not val:
                    continue
                if any(k in name for k in ("address", "search bar", "url", "location", "omnibox")):
                    return val
                if not fallback_url and any(dom in val.lower() for dom in ("youtube.com", "youtu.be")):
                    fallback_url = val
            except Exception:
                continue
    except Exception:
        pass
    return fallback_url


def _uia_click_button(
    win: Any,
    include_keywords: tuple[str, ...],
    exclude_keywords: tuple[str, ...] = (),
    budget_sec: float = 2.5,
) -> Optional[str]:
    """Locate and invoke/click a visible UIA Button inside the browser window within a strict time budget."""
    uia_win = _uia_root(win)
    if uia_win is None:
        return None
    deadline = time.monotonic() + budget_sec
    try:
        for btn in uia_win.descendants(control_type="Button"):
            if time.monotonic() > deadline:
                break
            try:
                raw_name = (btn.window_text() or "").strip()
                low = raw_name.lower()
            except Exception:
                continue
            if not low:
                continue
            if exclude_keywords and any(ex in low for ex in exclude_keywords):
                continue
            if any(k in low for k in include_keywords):
                try:
                    rect = btn.rectangle()
                    if rect.width() <= 0 or rect.height() <= 0:
                        continue
                except Exception:
                    continue
                try:
                    btn.invoke()
                except Exception:
                    btn.click_input()
                return raw_name
    except Exception:
        pass
    return None


def _is_uia_video_noise(title: str) -> bool:
    """Return True if hyperlink text is UI chrome, a comment timestamp, or non-video metadata."""
    clean = re.sub(r"\s+", " ", (title or "")).strip()
    if len(clean) < 6:
        return True
    low = clean.lower()
    if low in _UIA_NAV_IGNORE or low.startswith(("http://", "https://", "@", "#")):
        return True
    return any(pat.fullmatch(clean) for pat in _UIA_NOISE_PATTERNS)


def _uia_collect_video_links(win: Any, limit: int = 12, budget_sec: float = 3.5) -> list[tuple[str, Any]]:
    """Enumerate visible YouTube video links via UIA, filtering out comments, nav chrome, and same-video timestamps."""
    uia_win = _uia_root(win)
    if uia_win is None:
        return []

    cur_url = _uia_get_browser_url(win)
    cur_vid = _extract_video_id(cur_url) or ""

    try:
        win_rect = uia_win.rectangle()
        min_x = win_rect.left + (140 if win_rect.width() > 900 else 0)
        min_y = win_rect.top + 95
    except Exception:
        min_x, min_y = 0, 0

    results: list[tuple[str, Any]] = []
    seen_keys: set[str] = set()
    deadline = time.monotonic() + budget_sec
    try:
        for link in uia_win.descendants(control_type="Hyperlink"):
            if time.monotonic() > deadline:
                break
            try:
                title = re.sub(r"\s+", " ", (link.window_text() or "")).strip()
            except Exception:
                continue
            if _is_uia_video_noise(title):
                continue

            # Inspect UIA href (exposed by Chromium/Edge/Firefox on Hyperlink controls)
            href = _uia_read_value(link)
            dedup_key = title.lower()[:80]
            if href:
                href_low = href.lower()
                # Reject comment permalinks (&lc=), channels, hashtags, playlists-only, and non-video links
                if "&lc=" in href_low or "?lc=" in href_low:
                    continue
                if "/watch?v=" not in href_low and "/shorts/" not in href_low:
                    continue
                vid = _extract_video_id(href)
                if vid:
                    if cur_vid and vid == cur_vid:
                        continue
                    dedup_key = vid

            try:
                rect = link.rectangle()
                if rect.width() < 50 or rect.height() < 12:
                    continue
                if rect.left < min_x or rect.top < min_y:
                    continue
            except Exception:
                continue

            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            results.append((title[:140], link))
            if len(results) >= limit:
                break
    except Exception:
        pass
    return results


def _portless_try_skip_ad_active() -> bool:
    """Lightweight portless ad-skip check used by Auto-Guard when a YouTube browser window is active."""
    win, err = _find_youtube_window(foreground_only=True)
    if err or win is None:
        return False
    return bool(
        _uia_click_button(
            win,
            ("skip ad", "skip ads", "skip"),
            exclude_keywords=("skip navigation",),
            budget_sec=1.0,
        )
    )


def _run_portless_hybrid(action: str, p: dict[str, Any]) -> str:
    """Portless hybrid transport: combines process-filtered Windows UIA + native YouTube shortcuts."""
    if action == "search":
        q = str(p.get("query") or p.get("text") or "").strip()
        if not q:
            return "Search query is required."
        import webbrowser
        webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q))
        if p.get("play_first"):
            time.sleep(3.0)
            win, err = _focus_youtube_window()
            if not err and win is not None:
                links = _uia_collect_video_links(win, limit=5)
                if links:
                    title, ctrl = links[0]
                    try:
                        ctrl.invoke()
                    except Exception:
                        ctrl.click_input()
                    return f"Searched '{q}' and opened #1 (portless UIA): {title}"
        return f"Opened YouTube search for '{q}' in browser (portless mode)."

    cdp_only = {
        "set_speed": "Exact playback speed reading/setting requires CDP; use 'speed_up' or 'speed_down' in portless mode.",
        "set_quality": "Direct #movie_player quality locking requires Chrome CDP.",
        "chapters": "Reading chapter markers requires Chrome CDP.",
        "jump_chapter": "Jumping to chapters requires Chrome CDP.",
        "ab_loop": "Exact A-B repeat looping requires Chrome CDP.",
        "loop": "Toggling HTML5 video loop requires Chrome CDP.",
        "skip_sponsor": "SponsorBlock timestamp skipping requires live video.currentTime over Chrome CDP.",
        "transcript_context": "Timestamp-synced transcript recap requires live video.currentTime over Chrome CDP.",
        "autonomous": "Layer 3 browser-use autonomous tasks require an active Chrome CDP port.",
        "comment": "Reliable comment submission requires Chrome CDP.",
        "save_watch_later": "Watch Later playlist toggling requires Chrome CDP.",
        "pip": "Picture-in-Picture API requires Chrome CDP.",
    }
    if action in cdp_only:
        return f"{cdp_only[action]} Start Chrome with --remote-debugging-port=9222 (or action='launch_chrome')."

    win, err = _focus_youtube_window()
    if err or win is None:
        return str(err or "No open YouTube browser window found.")

    if action == "skip_ad":
        clicked = _uia_click_button(win, ("skip ad", "skip ads", "skip"), exclude_keywords=("skip navigation",))
        if clicked:
            return f"Ad skipped (portless UIA: '{clicked}')."
        return "No clickable Skip Ad button found in active YouTube window (portless UIA)."

    if action == "like":
        clicked = _uia_click_button(win, ("like this video", "i like this"), exclude_keywords=("dislike",))
        return f"Toggled like (portless UIA: '{clicked}')." if clicked else "Like button not found via portless UIA."

    if action == "dislike":
        clicked = _uia_click_button(win, ("dislike this video", "i dislike this"))
        return f"Toggled dislike (portless UIA: '{clicked}')." if clicked else "Dislike button not found via portless UIA."

    if action == "subscribe":
        clicked = _uia_click_button(win, ("subscribe",), exclude_keywords=("subscriptions", "subscribers"))
        return f"Clicked subscribe control (portless UIA: '{clicked}')." if clicked else "Subscribe button not found via portless UIA."

    if action == "list_videos":
        links = _uia_collect_video_links(win, limit=12)
        if not links:
            return "No clickable video links exposed via portless UIA (ensure YouTube tab is active and visible)."
        return "Visible videos (portless UIA):\n" + "\n".join(f"{i}. {t}" for i, (t, _) in enumerate(links, 1))

    if action == "click_video":
        idx = p.get("index")
        title_q = str(p.get("query") or p.get("target") or p.get("title") or "").strip()
        if idx is None and title_q:
            parsed_ord = _parse_ordinal_query(title_q)
            if parsed_ord is not None:
                idx = parsed_ord
                title_q = ""
        links = _uia_collect_video_links(win, limit=15)
        if not links:
            return "No clickable video links found via portless UIA."
        chosen: Optional[tuple[int, str, Any]] = None
        if title_q:
            ranked = sorted(
                ((_score_text_match(title_q, t), i, t, c) for i, (t, c) in enumerate(links, 1)),
                key=lambda x: x[0],
                reverse=True,
            )
            if ranked[0][0] >= 0.45:
                _, ci, ct, cc = ranked[0]
                chosen = (ci, ct, cc)
            else:
                sample = "; ".join(f"{i}. {t[:45]}" for i, (t, _) in enumerate(links[:5], 1))
                return f"No visible video matched '{title_q}' (portless UIA). Available: {sample}"
        else:
            want_i = int(idx) if idx is not None else 1
            if want_i < 1 or want_i > len(links):
                return f"Video index {want_i} out of range (portless UIA found {len(links)})."
            ct, cc = links[want_i - 1]
            chosen = (want_i, ct, cc)
        ci, ct, cc = chosen
        try:
            cc.invoke()
        except Exception:
            cc.click_input()
        return f"Opened video #{ci} (portless UIA): {ct}"

    if action in ("share", "copy_link"):
        url = _uia_get_browser_url(win)
        if not url:
            return "Could not read browser URL via UIA (portless mode)."
        copied = _copy_to_clipboard(url)
        return f"Copied URL to clipboard (portless UIA): {url}" if copied else f"Current URL (portless UIA): {url}"

    if action == "status":
        url = _uia_get_browser_url(win)
        title = (getattr(win, "title", "") or "").strip()
        vid = _extract_video_id(url)
        url_part = f" | {url}" if url else ""
        vid_part = f" | id={vid}" if vid else ""
        return f"[PORTLESS_UIA] {title}{vid_part}{url_part} | {_AUTO_GUARD.status()}"

    if action == "transcript_jump":
        topic = str(p.get("query") or p.get("text") or "").strip()
        if not topic:
            return "Specify a 'query' topic to locate in the video transcript."
        url = _uia_get_browser_url(win)
        vid = _extract_video_id(url)
        if not vid:
            return "Could not detect active YouTube video ID via UIA (ensure a watch page is open)."
        snippets = _fetch_transcript_snippets(vid)
        if not snippets:
            return "Transcript is unavailable for this video."
        hit = _find_topic_timestamp(snippets, topic)
        if not hit:
            return f"Topic '{topic}' was not found in this video's transcript."
        ts, excerpt, score = hit
        jump_sec = max(0, int(round(ts - 1.5)))
        import webbrowser
        webbrowser.open(f"https://www.youtube.com/watch?v={vid}&t={jump_sec}s")
        return f"Opened timestamp {_fmt_time(ts)} in browser (portless reload, match={score}): \"{excerpt}\""

    try:
        import pyautogui  # type: ignore[import-not-found]
    except ImportError:
        return "pyautogui is not installed for portless keyboard shortcuts."

    steps = max(1, min(10, int(p.get("steps") or 1)))
    if action in ("play", "pause", "toggle"):
        pyautogui.press("k")
        return f"Toggled playback ({action}, portless hotkey)."
    if action in ("mute", "unmute"):
        pyautogui.press("m")
        return "Toggled mute (portless hotkey)."
    if action == "volume_up":
        for _ in range(steps):
            pyautogui.press("up")
        return "Increased volume (portless hotkey)."
    if action == "volume_down":
        for _ in range(steps):
            pyautogui.press("down")
        return "Decreased volume (portless hotkey)."
    if action == "speed_up":
        for _ in range(steps):
            pyautogui.hotkey("shift", ".")
        return "Increased playback speed (portless hotkey)."
    if action == "speed_down":
        for _ in range(steps):
            pyautogui.hotkey("shift", ",")
        return "Decreased playback speed (portless hotkey)."
    if action == "fullscreen":
        pyautogui.press("f")
        return "Toggled fullscreen (portless hotkey)."
    if action == "theater_mode":
        pyautogui.press("t")
        return "Toggled theater mode (portless hotkey)."
    if action == "miniplayer":
        pyautogui.press("i")
        return "Toggled miniplayer (portless hotkey)."
    if action == "captions":
        pyautogui.press("c")
        return "Toggled captions (portless hotkey)."
    if action == "restart":
        pyautogui.press("0")
        return "Restarted video (portless hotkey)."
    if action == "next":
        pyautogui.hotkey("shift", "n")
        return "Switched to next video (portless hotkey)."
    if action == "previous":
        pyautogui.hotkey("shift", "p")
        return "Switched to previous video (portless hotkey)."
    if action in ("seek_forward", "seek_backward"):
        total_s = float(_parse_timestamp(p.get("minutes")) or 0.0) * 60.0 + float(_parse_timestamp(p.get("seconds")) or 0.0)
        if total_s <= 0:
            total_s = 10.0
        fwd = action == "seek_forward"
        key_ten, key_five = ("l", "right") if fwd else ("j", "left")
        sec_i = max(5, int(round(total_s)))
        tens = min(30, sec_i // 10)
        fives = 1 if (sec_i % 10) >= 3 else 0
        for k in ([key_ten] * tens + [key_five] * fives) or [key_ten]:
            pyautogui.press(k)
            time.sleep(0.03)
        capped = " (capped at 300s in portless mode; use CDP for longer exact seeks)" if sec_i > 300 else ""
        return f"Seeked {'forward' if fwd else 'backward'} ~{tens * 10 + fives * 5}s (portless hotkey){capped}."
    if action == "seek_to":
        pct = p.get("percent")
        if pct is not None:
            digit = str(max(0, min(9, int(round(float(pct) / 10.0)))))
            pyautogui.press(digit)
            return f"Jumped to ~{int(digit) * 10}% (portless hotkey)."
        ts_val = _parse_timestamp(p.get("timestamp"))
        if ts_val is None and (p.get("minutes") is not None or p.get("seconds") is not None):
            ts_val = float(_parse_timestamp(p.get("minutes")) or 0.0) * 60.0 + float(_parse_timestamp(p.get("seconds")) or 0.0)
        if ts_val is not None:
            url = _uia_get_browser_url(win)
            vid = _extract_video_id(url)
            if vid:
                import webbrowser
                webbrowser.open(f"https://www.youtube.com/watch?v={vid}&t={max(0, int(round(ts_val)))}s")
                return f"Opened video at {_fmt_time(ts_val)} (portless URL reload)."
        return "Provide 'percent' or enable Chrome CDP for seamless exact timestamp seeking."
    if action == "scroll":
        pyautogui.scroll(-500 if str(p.get("direction", "down")).lower() != "up" else 500)
        return "Scrolled page (portless hotkey)."
    return f"Unsupported action '{action}' in portless mode."


# ─────────────────────────────────────────────────────────────────────────────
# Public Plugin Entry Points
# ─────────────────────────────────────────────────────────────────────────────
def run(
    parameters: Optional[dict[str, Any]] = None,
    player: Any = None,
    session_memory: Any = None,
    **kwargs: Any,
) -> str:
    p = dict(parameters) if isinstance(parameters, dict) else {}
    if kwargs:
        p.update(kwargs)

    raw_action = str(p.get("action") or "status").strip().lower().replace("-", "_").replace(" ", "_")
    action = _ACTION_ALIASES.get(raw_action, raw_action)
    preferred_port = int(p["port"]) if p.get("port") else None

    if action == "launch_chrome":
        return _launch_chrome_cdp(port=preferred_port)

    if action == "auto_guard":
        mode = str(p.get("mode") or p.get("query") or "status").strip().lower()
        if mode in ("start", "on", "enable", "true"):
            return _AUTO_GUARD.start(port=preferred_port)
        if mode in ("stop", "off", "disable", "false"):
            return _AUTO_GUARD.stop()
        return _AUTO_GUARD.status()

    port = _find_cdp_port(preferred_port)
    if port is not None:
        try:
            return _run_cdp(port, action, p)
        except Exception as exc:
            if action in (
                "play", "pause", "toggle", "mute", "unmute", "fullscreen",
                "theater_mode", "captions", "restart", "skip_ad",
            ):
                return _run_portless_hybrid(action, p)
            return f"YouTube CDP error (port {port}): {exc}"

    return _run_portless_hybrid(action, p)


def execute(
    parameters: Optional[dict[str, Any]] = None,
    player: Any = None,
    session_memory: Any = None,
    **kwargs: Any,
) -> str:
    return run(parameters=parameters, player=player, session_memory=session_memory, **kwargs)


def youtube_controller(
    parameters: Optional[dict[str, Any]] = None,
    player: Any = None,
    session_memory: Any = None,
    **kwargs: Any,
) -> str:
    return run(parameters=parameters, player=player, session_memory=session_memory, **kwargs)

# === YT_VIDEO_SHORTS_SEPARATION_V1 ===
_ACTION_ALIASES.update({
    "list_shorts": "list_shorts", "shorts": "list_shorts", "visible_shorts": "list_shorts",
    "click_short": "click_short", "open_short": "click_short", "play_short": "click_short",
})

_JS_COLLECT_VIDEOS = r"""
const isVisible = (el) => {
  if (!el) return false;
  const r = el.getBoundingClientRect();
  const st = window.getComputedStyle(el);
  return r.width > 20 && r.height > 10 && st.visibility !== 'hidden' && st.display !== 'none';
};
const curUrl = window.location.href;
const curVid = (curUrl.match(/[?&]v=([^&]+)/) || curUrl.match(/\/shorts\/([^?&/]+)/) || [])[1] || '';
const seen = new Set();
const items = [];
const selectors = [
  'ytd-video-renderer a#video-title',
  'ytd-rich-item-renderer a#video-title-link',
  'ytd-compact-video-renderer a#thumbnail, ytd-compact-video-renderer a.yt-simple-endpoint',
  'yt-lockup-view-model a[href*="/watch?v="]',
  'ytd-playlist-panel-video-renderer a#wc-endpoint',
  'ytd-reel-item-renderer a[href*="/shorts/"]',
  'ytm-shorts-lockup-view-model a[href*="/shorts/"], ytm-shorts-lockup-view-model-v2 a[href*="/shorts/"]',
  'a#video-title[href*="/watch"]',
  'a[href*="/watch?v="]',
  'a[href*="/shorts/"]'
];
for (const sel of selectors) {
  for (const a of document.querySelectorAll(sel)) {
    const href = a.href || a.getAttribute('href') || '';
    const isShortHref = href.includes('/shorts/');
    const isWatchHref = href.includes('/watch?v=');
    if (!isWatchHref && !isShortHref) continue;
    if (href.includes('&lc=') || href.includes('?lc=')) continue;
    const vid = (href.match(/[?&]v=([^&]+)/) || href.match(/\/shorts\/([^?&/]+)/) || [])[1] || href;
    if (!vid || (curVid && vid === curVid)) continue;
    if (!isVisible(a)) continue;
    const card = a.closest('ytd-video-renderer, ytd-compact-video-renderer, ytd-rich-item-renderer, yt-lockup-view-model, ytd-playlist-panel-video-renderer, ytd-reel-item-renderer, ytm-shorts-lockup-view-model, ytm-shorts-lockup-view-model-v2') || a;
    if (card.closest('ytd-ad-slot-renderer, ytd-promoted-video-renderer, ytd-promoted-sparkles-web-renderer')) continue;
    const isShort = isShortHref || !!card.closest('ytd-reel-shelf-renderer, ytd-reel-item-renderer, ytm-shorts-lockup-view-model, ytm-shorts-lockup-view-model-v2');
    let title = (a.getAttribute('title') || a.getAttribute('aria-label') || '').trim();
    if (!title || title.length < 3) {
      const tEl = card.querySelector('#video-title, h3, .yt-lockup-metadata-view-model__title, span#video-title');
      title = ((tEl && (tEl.getAttribute('title') || tEl.innerText)) || a.innerText || '').trim();
    }
    title = title.replace(/\s+/g, ' ').trim();
    if (!title || title.length < 2) continue;
    if (seen.has(vid)) continue;
    seen.add(vid);
    items.push({ vid, href, kind: isShort ? 'short' : 'video', title: title.slice(0, 140), el: a });
    if (items.length >= 30) break;
  }
  if (items.length >= 25) break;
}
"""

def _resolve_media_kind(action: str, p: dict[str, Any]) -> str:
    """Return 'video' (default), 'short', or 'all' for listing/clicking YouTube items."""
    if action in ("list_shorts", "click_short") or p.get("shorts_only"):
        return "short"
    raw = str(p.get("content_type") or p.get("kind") or p.get("media_type") or "").strip().lower()
    if raw in ("short", "shorts", "reel", "reels"):
        return "short"
    if raw in ("all", "both") or p.get("include_shorts"):
        return "all"
    return "video"

_orig_uia_collect_v33 = _uia_collect_video_links

def _uia_collect_video_links(
    win: Any,
    limit: int = 12,
    budget_sec: float = 3.5,
    media_kind: str = "video",
) -> list[tuple[str, Any]]:
    """Enumerate visible YouTube videos or Shorts via UIA, strictly separating /watch?v= vs /shorts/."""
    uia_win = _uia_root(win)
    if uia_win is None:
        return []

    cur_url = _uia_get_browser_url(win)
    cur_vid = _extract_video_id(cur_url) or ""

    try:
        win_rect = uia_win.rectangle()
        min_x = win_rect.left + (140 if win_rect.width() > 900 else 0)
        min_y = win_rect.top + 95
    except Exception:
        min_x, min_y = 0, 0

    results: list[tuple[str, Any]] = []
    seen_keys: set[str] = set()
    deadline = time.monotonic() + budget_sec
    try:
        for link in uia_win.descendants(control_type="Hyperlink"):
            if time.monotonic() > deadline:
                break
            try:
                title = re.sub(r"\s+", " ", (link.window_text() or "")).strip()
            except Exception:
                continue
            if _is_uia_video_noise(title):
                continue

            href = _uia_read_value(link)
            dedup_key = title.lower()[:80]
            is_short: Optional[bool] = None
            if href:
                href_low = href.lower()
                if "&lc=" in href_low or "?lc=" in href_low:
                    continue
                if "/shorts/" in href_low:
                    is_short = True
                elif "/watch?v=" in href_low:
                    is_short = False
                else:
                    continue
                vid = _extract_video_id(href)
                if vid:
                    if cur_vid and vid == cur_vid:
                        continue
                    dedup_key = vid

            try:
                rect = link.rectangle()
                if rect.width() < 50 or rect.height() < 12:
                    continue
                if rect.left < min_x or rect.top < min_y:
                    continue
                if is_short is None:
                    # Fallback heuristic only when browser does not expose href on Hyperlink
                    is_short = bool(
                        re.search(r"#shorts?\b", title, re.I)
                        or (rect.height() > rect.width() * 1.15)
                    )
            except Exception:
                continue

            if media_kind == "video" and is_short:
                continue
            if media_kind == "short" and not is_short:
                continue

            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            label = f"[{'SHORT' if is_short else 'VIDEO'}] {title[:130]}" if media_kind == "all" else title[:140]
            results.append((label, link))
            if len(results) >= limit:
                break
    except Exception:
        pass
    return results

_orig_run_cdp_v33 = _run_cdp

def _run_cdp(port: int, action: str, p: dict[str, Any]) -> str:
    if action in ("list_videos", "list_shorts", "click_video", "click_short"):
        tab = _pick_youtube_tab(port)
        if tab is None:
            return f"No YouTube tab found on Chrome CDP port {port}."
        media = _resolve_media_kind(action, p)
        all_items = _cdp_eval(
            tab,
            _JS_COLLECT_VIDEOS
            + "\nreturn items.map(x => ({vid: x.vid, kind: x.kind, title: x.title, href: x.href}));",
        ) or []
        filtered = [
            x for x in all_items
            if media == "all" or x.get("kind") == media
        ]
        noun = "shorts" if media == "short" else ("items" if media == "all" else "videos")
        if action in ("list_videos", "list_shorts"):
            if not filtered:
                return f"No clickable {noun} detected on the active YouTube tab."
            lines = []
            for i, v in enumerate(filtered[:12], 1):
                tag = f"[{'SHORT' if v.get('kind') == 'short' else 'VIDEO'}] " if media == "all" else ""
                lines.append(f"{i}. {tag}{v['title']}")
            return f"Visible {noun}:\n" + "\n".join(lines)

        idx = p.get("index")
        title_q = str(p.get("query") or p.get("target") or p.get("title") or "").strip()
        if idx is None and title_q:
            parsed_ord = _parse_ordinal_query(title_q)
            if parsed_ord is not None:
                idx = parsed_ord
                title_q = ""
        if not filtered:
            return f"No clickable {noun} found on the current YouTube page."
        chosen = None
        chosen_idx = 1
        if title_q:
            ranked = sorted(
                ((_score_text_match(title_q, v["title"]), i, v) for i, v in enumerate(filtered, 1)),
                key=lambda x: x[0],
                reverse=True,
            )
            if ranked[0][0] >= 0.45:
                _, chosen_idx, chosen = ranked[0]
            else:
                sample = "; ".join(f"{i}. {v['title'][:45]}" for i, v in enumerate(filtered[:5], 1))
                return f"No visible {noun[:-1]} matched '{title_q}'. Available: {sample}"
        else:
            want_i = int(idx) if idx is not None else 1
            if want_i < 1 or want_i > len(filtered):
                return f"Index {want_i} out of range (visible {noun}: {len(filtered)})."
            chosen_idx = want_i
            chosen = filtered[want_i - 1]
        res = _cdp_eval(
            tab,
            _JS_COLLECT_VIDEOS
            + f"\nconst target = items.find(x => x.vid === {json.dumps(chosen['vid'])});"
            + "\nif (target && target.el) { target.el.scrollIntoView({behavior:'instant', block:'center'}); target.el.click(); return {ok:true, title:target.title}; }"
            + f"\nwindow.location.href = {json.dumps(chosen['href'])}; return {{ok:true, title:{json.dumps(chosen['title'])}}};",
            bring_to_front=True,
        ) or {}
        if res.get("ok"):
            kind_lbl = "short" if chosen.get("kind") == "short" else "video"
            return f"Opened {kind_lbl} #{chosen_idx}: {res.get('title')}"
        return "Failed to open the target item."
    return _orig_run_cdp_v33(port, action, p)

_orig_run_portless_v33 = _run_portless_hybrid

def _run_portless_hybrid(action: str, p: dict[str, Any]) -> str:
    if action in ("list_videos", "list_shorts", "click_video", "click_short"):
        win, err = _focus_youtube_window()
        if err or win is None:
            return str(err or "No open YouTube browser window found.")
        media = _resolve_media_kind(action, p)
        noun = "shorts" if media == "short" else ("items" if media == "all" else "videos")
        links = _uia_collect_video_links(win, limit=15 if "click" in action else 12, media_kind=media)
        if action in ("list_videos", "list_shorts"):
            if not links:
                return f"No clickable {noun} exposed via portless UIA (ensure YouTube tab is active)."
            return f"Visible {noun} (portless UIA):\n" + "\n".join(f"{i}. {t}" for i, (t, _) in enumerate(links, 1))
        idx = p.get("index")
        title_q = str(p.get("query") or p.get("target") or p.get("title") or "").strip()
        if idx is None and title_q:
            parsed_ord = _parse_ordinal_query(title_q)
            if parsed_ord is not None:
                idx = parsed_ord
                title_q = ""
        if not links:
            return f"No clickable {noun} found via portless UIA."
        chosen_t = None
        chosen_c = None
        chosen_i = 1
        if title_q:
            ranked = sorted(
                ((_score_text_match(title_q, t), i, t, c) for i, (t, c) in enumerate(links, 1)),
                key=lambda x: x[0],
                reverse=True,
            )
            if ranked[0][0] >= 0.45:
                _, chosen_i, chosen_t, chosen_c = ranked[0]
            else:
                sample = "; ".join(f"{i}. {t[:45]}" for i, (t, _) in enumerate(links[:5], 1))
                return f"No visible {noun[:-1]} matched '{title_q}' (portless UIA). Available: {sample}"
        else:
            want_i = int(idx) if idx is not None else 1
            if want_i < 1 or want_i > len(links):
                return f"Index {want_i} out of range (portless UIA found {len(links)} {noun})."
            chosen_i = want_i
            chosen_t, chosen_c = links[want_i - 1]
        try:
            chosen_c.invoke()
        except Exception:
            chosen_c.click_input()
        kind_lbl = "short" if media == "short" else "video"
        return f"Opened {kind_lbl} #{chosen_i} (portless UIA): {chosen_t}"
    return _orig_run_portless_v33(action, p)
# === END YT_VIDEO_SHORTS_SEPARATION_V1 ===

# === YT_SHORTS_SWIPE_V1 ===
_ACTION_ALIASES.update({
    "next_short": "next_short", "swipe_short": "next_short", "swipe_next": "next_short",
    "swipe_up": "next_short", "next_reel": "next_short", "swipe": "next_short",
    "prev_short": "prev_short", "previous_short": "prev_short", "swipe_prev": "prev_short",
    "swipe_previous": "prev_short", "swipe_down": "prev_short", "prev_reel": "prev_short",
})

if "next_short" not in PLUGIN.get("description", ""):
    PLUGIN["description"] = PLUGIN["description"].replace(
        "'click_short' (open a visible Short by 1-based index or title query), ",
        "'click_short' (open a visible Short by 1-based index or title query), "
        "'next_short' / 'prev_short' (swipe to next or previous Short; supports steps=N), ",
    )
    if "next_short" not in PLUGIN["description"]:
        PLUGIN["description"] += " Supports 'next_short' and 'prev_short' to swipe Shorts."
_act_p = ((PLUGIN.get("parameters") or {}).get("properties") or {}).get("action")
if isinstance(_act_p, dict) and "next_short" not in str(_act_p.get("description", "")):
    _act_p["description"] = str(_act_p["description"]).replace("'click_short', ", "'click_short', 'next_short', 'prev_short', ")
    if "next_short" not in _act_p["description"]:
        _act_p["description"] += " Also: 'next_short', 'prev_short'."

def _cdp_swipe_short(tab: dict[str, Any], forward: bool = True, steps: int = 1) -> str:
    n, d = max(1, min(10, int(steps or 1))), ("next" if forward else "previous")
    res = _cdp_eval(
        tab,
        f"""
        const sleep=ms=>new Promise(r=>setTimeout(r,ms)),fwd={json.dumps(forward)},steps={n};
        const sels=fwd?['#navigation-button-down button','ytd-shorts button[aria-label="Next video"]','button[aria-label*="Next video" i]']:['#navigation-button-up button','ytd-shorts button[aria-label="Previous video"]','button[aria-label*="Previous video" i]'];
        const info=()=>{{const a=document.querySelector('ytd-reel-video-renderer[is-active]'),t=a&&a.querySelector('h2,#overlay h2,.ytShortsVideoTitleViewModelShortsVideoTitle');return {{url:location.href,title:((t&&t.innerText)||document.title||'').replace(/\\s+/g,' ').trim().slice(0,120)}};}};
        const before=info();let m='none';
        for(let i=0;i<steps;i++){{
          const sb=location.href;let ok=false;
          for(const s of sels){{const b=document.querySelector(s);if(b&&!b.disabled&&b.getBoundingClientRect().width>0){{b.click();ok=true;m='button';break;}}}}
          if(!ok){{const sc=document.querySelector('#shorts-container')||document.querySelector('ytd-shorts');if(sc&&sc.scrollHeight>sc.clientHeight){{sc.scrollBy({{top:(fwd?1:-1)*Math.max(sc.clientHeight,600),behavior:'smooth'}});m='scroll';}}else{{const k=fwd?'ArrowDown':'ArrowUp',c=fwd?40:38;document.dispatchEvent(new KeyboardEvent('keydown',{{key:k,code:k,keyCode:c,which:c,bubbles:true}}));m='key';}}}}
          await sleep(450);
          if(location.href===sb&&m==='button'){{const sc=document.querySelector('#shorts-container');if(sc){{sc.scrollBy({{top:(fwd?1:-1)*Math.max(sc.clientHeight,600),behavior:'smooth'}});m='button+scroll';await sleep(400);}}}}
        }}
        const after=info();return {{ok:true,changed:after.url!==before.url,m,title:after.title,after:after.url}};
        """,
        bring_to_front=True,
    ) or {}
    if not res.get("ok"):
        return f"Could not swipe to {d} Short."
    return f"Swiped to {d} Short ({res.get('m')}): {res.get('title') or res.get('after')}"

def _portless_swipe_short(win: Any, forward: bool = True, steps: int = 1) -> str:
    n, d = max(1, min(10, int(steps or 1))), ("next" if forward else "previous")
    bkeys = ("next video",) if forward else ("previous video",)
    kname, wamt = ("down", -600) if forward else ("up", 600)
    before, m = _uia_get_browser_url(win), "none"
    for _ in range(n):
        sb = _uia_get_browser_url(win)
        if _uia_click_button(win, bkeys, exclude_keywords=("chapter",), budget_sec=1.4):
            m = "uia_button"
            time.sleep(0.35)
            continue
        try:
            import pyautogui  # type: ignore[import-not-found]
            pyautogui.press(kname)
            time.sleep(0.35)
            if _uia_get_browser_url(win) != sb:
                m = f"key_{kname}"
                continue
            cx = int(getattr(win, "left", 0) + max(200, getattr(win, "width", 800)) // 2)
            cy = int(getattr(win, "top", 0) + max(200, getattr(win, "height", 600)) // 2)
            pyautogui.moveTo(cx, cy, duration=0.05)
            pyautogui.scroll(wamt)
            m = "wheel"
            time.sleep(0.35)
        except Exception as exc:
            return f"Portless Short swipe failed: {exc}"
    after = _uia_get_browser_url(win)
    if after and before and after != before:
        return f"Swiped to {d} Short (portless {m}): {after}"
    return f"Swiped {d} Short x{n} (portless {m})."

_prev_run_cdp_swipe = _run_cdp
def _run_cdp(port: int, action: str, p: dict[str, Any]) -> str:
    if action in ("next_short", "prev_short", "next", "previous", "scroll"):
        tab = _pick_youtube_tab(port)
        if tab is not None:
            on_s, st = "/shorts/" in str(tab.get("url") or "").lower(), int(p.get("steps") or 1)
            if action in ("next_short", "prev_short"):
                return _cdp_swipe_short(tab, forward=(action == "next_short"), steps=st)
            if on_s and action in ("next", "previous"):
                return _cdp_swipe_short(tab, forward=(action == "next"), steps=st)
            if on_s and action == "scroll":
                dr = str(p.get("direction") or ("up" if "up" in str(p.get("action") or "").lower() else "down")).lower()
                return _cdp_swipe_short(tab, forward=(dr != "up"), steps=st)
    return _prev_run_cdp_swipe(port, action, p)

_prev_run_portless_swipe = _run_portless_hybrid
def _run_portless_hybrid(action: str, p: dict[str, Any]) -> str:
    if action in ("next_short", "prev_short", "next", "previous", "scroll"):
        win, err = _focus_youtube_window()
        if err or win is None:
            return str(err or "No open YouTube browser window found.")
        st = int(p.get("steps") or 1)
        if action in ("next_short", "prev_short"):
            return _portless_swipe_short(win, forward=(action == "next_short"), steps=st)
        if "/shorts/" in _uia_get_browser_url(win).lower():
            if action in ("next", "previous"):
                return _portless_swipe_short(win, forward=(action == "next"), steps=st)
            if action == "scroll":
                dr = str(p.get("direction") or ("up" if "up" in str(p.get("action") or "").lower() else "down")).lower()
                return _portless_swipe_short(win, forward=(dr != "up"), steps=st)
    return _prev_run_portless_swipe(action, p)
# === END YT_SHORTS_SWIPE_V1 ===

# === YT_BG_TAB_SWITCH_V1 ===
def _is_browser_window(win: Any) -> bool:
    title = (getattr(win, "title", "") or "").strip()
    if not title:
        return False
    low = title.lower()
    if any(bad in low for bad in _NON_BROWSER_TITLE_HINTS):
        return False
    proc = _hwnd_process_name(_window_hwnd(win))
    if proc:
        return proc in _BROWSER_PROCESS_NAMES
    return any(b in low for b in ("chrome", "edge", "firefox", "brave", "opera", "vivaldi", "arc", "chromium"))

def _uia_find_youtube_tab_item(win: Any, budget_sec: float = 1.4):
    uia_win = _uia_root(win)
    if uia_win is None:
        return None
    try:
        spec = uia_win.child_window(control_type="TabItem", title_re=r"(?i).*youtube.*", found_index=0)
        if spec.exists(timeout=0.35):
            return spec.wrapper_object()
    except Exception:
        pass
    deadline = time.monotonic() + budget_sec
    try:
        for tab_item in uia_win.descendants(control_type="TabItem", depth=10):
            if time.monotonic() > deadline:
                break
            try:
                if "youtube" in (tab_item.window_text() or "").lower():
                    return tab_item
            except Exception:
                continue
    except Exception:
        pass
    return None

_prev_focus_yt_win_bg = _focus_youtube_window

def _focus_youtube_window():
    win, err = _prev_focus_yt_win_bg()
    if win is not None:
        return win, None
    # Background tab fallback: check open browser windows for a non-active YouTube TabItem
    try:
        import pygetwindow as gw  # type: ignore[import-not-found]
        _ensure_dpi_aware()
        b_wins = [w for w in gw.getAllWindows() if _is_browser_window(w)]
    except Exception:
        return None, err
    b_wins.sort(key=lambda w: bool(getattr(w, "isMinimized", False)))
    for bw in b_wins[:4]:
        tab_item = _uia_find_youtube_tab_item(bw)
        if tab_item is None:
            continue
        try:
            if getattr(bw, "isMinimized", False):
                bw.restore()
                time.sleep(0.15)
            bw.activate()
            time.sleep(0.15)
        except Exception:
            pass
        try:
            tab_item.select()
        except Exception:
            try:
                tab_item.invoke()
            except Exception:
                try:
                    tab_item.click_input()
                except Exception:
                    continue
        time.sleep(0.25)
        return bw, None
    return None, err
# === END YT_BG_TAB_SWITCH_V1 ===

# === YT_SHORTS_SWIPE_V2_GUARD ===
_v1_cdp_sw, _v1_pl_sw = _cdp_swipe_short, _portless_swipe_short
def _uia_fast_btn(w, pat):
 u = _uia_root(w)
 if not u: return None
 try:
  sp = u.child_window(control_type='Button', title_re=pat, found_index=0)
  if sp.exists(timeout=0.45):
   b = sp.wrapper_object()
   if b.rectangle().width() > 0:
    try: b.invoke()
    except Exception: b.click_input()
    return b.window_text() or 'btn'
 except Exception: pass
 return None
def _cdp_swipe_short(tab, forward=True, steps=1):
 u = str(tab.get('url') or '')
 if '/shorts/' not in u.lower(): return f'Not on Shorts page ({u}). Open a Short first (click_short).'
 return _v1_cdp_sw(tab, forward=forward, steps=steps)
def _portless_swipe_short(w, forward=True, steps=1):
 b, d = _uia_get_browser_url(w), ('next' if forward else 'previous')
 if '/shorts/' not in b.lower(): return f'Not on Shorts page ({b or w.title}). Open a Short first (click_short).'
 pat = r'(?i)^next video$' if forward else r'(?i)^previous video$'
 if int(steps or 1) == 1 and _uia_fast_btn(w, pat):
  time.sleep(0.55)
  a = _uia_get_browser_url(w)
  if a and a != b: return f'Swiped to {d} Short (portless uia_fast): {a}'
 res = _v1_pl_sw(w, forward=forward, steps=steps)
 a = _uia_get_browser_url(w)
 return res if (a and a != b) else f'Swipe did not change Short (still on {a or b}).'
