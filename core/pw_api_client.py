"""
core/pw_api_client.py — Complete Physics Wallah Backend API Client (api.penpencil.co).

Zero-dependency (uses Python stdlib urllib.request) full port of pw-client v3.0.0 +
pw-video-downloader (ffmpeg HLS):
  - Auto-extracts & caches Bearer token from live Chrome CDP tab into config/pw_token.json.
  - Complete Enrolled Course API:
      * list_batches       : GET /batch-service/v1/batches/purchased-batches
      * batch_subjects     : GET /v3/batches/{batch_id}/details
      * subject_chapters   : GET /v2/batches/{batch_id}/subject/{sub_id}/topics
      * chapter_contents   : GET /batch-service/v3/batch-subject-schedules/{batch_id}/subject/{sub_id}/contents
                             AND /v3/test-service/tests/new-dpp-list (for type='dpp')
      * announcements      : GET /v1/batches/{batch_id}/announcement/v2
      * dashboard_stats    : GET /v3/performance/lecture & /v3/performance/lecture/subjects & /v3/performance/quiz
      * recent_lectures    : GET /v3/video-stats/recent-watch
      * verify_token       : POST /v3/oauth/verify-token
      * download_file      : Downloads Notes / DPP PDF / Slide image to Desktop/PW_Downloads
      * download_video_hls : Uses ffmpeg (if installed) to save an HLS .m3u8 lecture to Desktop/PW_Downloads
"""

from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from core.pw_cdp_bridge import cdp_browser_fetch, extract_live_token

BASE_URL = "https://api.penpencil.co"
ORG_ID = "5eb393ee95fab7468a79d189"
TOKEN_FILE = Path("config/pw_token.json")
_DESKTOP = Path.home() / "Desktop"
DOWNLOAD_DIR = (_DESKTOP / "PW_Downloads") if _DESKTOP.exists() else (Path.home() / "PW_Downloads")


def build_headers(token: Optional[str] = None) -> dict[str, str]:
    headers = {
        "accept": "*/*",
        "accept-language": "en-US,en;q=0.9",
        "cache-control": "no-cache",
        "client-id": ORG_ID,
        "client-type": "WEB",
        "client-version": "200",
        "content-type": "application/json",
        "origin": "https://www.pw.live",
        "pragma": "no-cache",
        "randomid": "606c4ee7-f122-4445-b517-ce26330db6b0",
        "referer": "https://www.pw.live/",
        "sec-ch-ua": '"Chromium";v="148", "Google Chrome";v="148", "Not/A)Brand";v="99"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": (
            '"macOS"' if platform.system() == "Darwin"
            else ('"Linux"' if platform.system() == "Linux" else '"Windows"')
        ),
        "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors",
        "sec-fetch-site": "cross-site",
        "user-agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"
            if platform.system() == "Darwin"
            else (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"
                if platform.system() == "Linux"
                else "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"
            )
        ),
        "x-requested-with": "XMLHttpRequest",
        "x-sdk-version": "0.0.25",
    }
    if token:
        clean = token.replace("Bearer ", "").replace("bearer ", "").strip()
        headers["Authorization"] = f"Bearer {clean}"
    return headers


def save_token(token: str) -> str:
    clean = token.replace("Bearer ", "").replace("bearer ", "").strip()
    if not clean:
        return "Empty token provided."
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(json.dumps({"token": clean}, indent=2), encoding="utf-8")
    return "PW Bearer token saved to config/pw_token.json."


def get_token() -> Optional[str]:
    live = extract_live_token()
    if live:
        try:
            save_token(live)
        except Exception:
            pass
        return live
    try:
        if TOKEN_FILE.exists():
            data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            tok = str(data.get("token") or "").strip()
            if tok:
                return tok
    except Exception:
        pass
    return None


def _api_req(
    method: str,
    path: str,
    params: Optional[dict[str, Any]] = None,
    body: Optional[dict[str, Any]] = None,
    token: Optional[str] = None,
    base_url: str = BASE_URL,
) -> tuple[bool, Any]:
    tok = token or get_token()
    if not tok:
        return False, (
            "PW auth token nahi mila. Pehle scripts/LAUNCH_PW_CHROME.bat se PW khol lo (token auto-save ho jayega), "
            "ya 'save_token' se apna Bearer token save karo."
        )
    url = base_url + path
    if params:
        url += "?" + urllib.parse.urlencode(params)

    # Layer 1 (Primary for live PW API): fetch() INSIDE Chrome CDP (bypasses Cloudflare 403!)
    if base_url == BASE_URL:
        cdp_res = cdp_browser_fetch(method, url, body=body, token=tok, timeout=14.0)
        if isinstance(cdp_res, dict) and cdp_res.get("status"):
            if cdp_res.get("ok") and cdp_res.get("data") is not None:
                return True, cdp_res["data"]
            st = cdp_res.get("status")
            if st not in (401, 403):
                return False, f"PW API HTTP {st}: {cdp_res.get('statusText') or cdp_res.get('text', '')[:120]}"

    # Layer 2 (Fallback / Mock tests): httpx -> urllib.request with full pw-client headers
    headers = build_headers(tok)
    try:
        import httpx
        with httpx.Client(timeout=14.0, follow_redirects=True) as client:
            r = client.request(method, url, json=body, headers=headers)
            if 200 <= r.status_code < 300:
                return True, (r.json() if r.text.strip() else {})
            return False, f"PW API HTTP {r.status_code}: {r.reason_phrase or r.text[:120]}"
    except ImportError:
        pass
    except Exception:
        pass

    data_bytes = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=14.0) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return True, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        return False, f"PW API HTTP {e.code}: {e.reason}"
    except Exception as e:
        return False, f"PW API request failed: {e}"


def verify_token(base_url: str = BASE_URL) -> str:
    ok, data = _api_req("POST", "/v3/oauth/verify-token", base_url=base_url)
    if not ok:
        return f"Token invalid ya expired: {data}"
    return "PW Bearer token VALID aur active hai!"


def list_batches(page: int = 1, base_url: str = BASE_URL) -> str:
    ok, data = _api_req("GET", "/batch-service/v1/batches/purchased-batches", {"page": page}, base_url=base_url)
    if not ok:
        return str(data)
    items = data.get("data") or []
    if not items:
        return "Koi enrolled PW batch nahi mila."
    lines = ["Your Enrolled PW Batches:"]
    for i, b in enumerate(items[:12], 1):
        name = b.get("name") or b.get("slug") or "Batch"
        bid = b.get("_id") or ""
        lines.append(f"{i}. {name} (batch_id: {bid})")
    return "\n".join(lines)


def batch_subjects(batch_id: str, base_url: str = BASE_URL) -> str:
    if not batch_id:
        return "batch_subjects ke liye batch_id chahiye (pehle 'list_batches' chalao)."
    ok, data = _api_req("GET", f"/v3/batches/{batch_id}/details", base_url=base_url)
    if not ok:
        return str(data)
    subs = (data.get("data") or {}).get("subjects") or []
    if not subs:
        return "Is batch mein koi subject nahi mila."
    lines = [f"Subjects in Batch {batch_id}:"]
    for i, s in enumerate(subs, 1):
        sname = s.get("subject") or s.get("slug") or "Subject"
        sid = s.get("_id") or ""
        lecs = s.get("lectureCount") or 0
        lines.append(f"{i}. {sname} — {lecs} lectures (sub_id: {sid})")
    return "\n".join(lines)


def subject_chapters(batch_id: str, sub_id: str, page: int = 1, base_url: str = BASE_URL) -> str:
    if not batch_id or not sub_id:
        return "subject_chapters ke liye batch_id aur sub_id dono chahiye."
    ok, data = _api_req("GET", f"/v2/batches/{batch_id}/subject/{sub_id}/topics", {"page": page}, base_url=base_url)
    if not ok:
        return str(data)
    topics = data.get("data") or []
    if not topics:
        return "Is subject mein koi chapter nahi mila."
    lines = ["Chapters:"]
    for i, ch in enumerate(topics[:20], 1):
        lines.append(
            f"{i}. {ch.get('name')} | Videos: {ch.get('lectureVideos', 0)} | Notes: {ch.get('notes', 0)} "
            f"(chapter_id: {ch.get('_id')})"
        )
    return "\n".join(lines)


def chapter_contents(
    batch_id: str,
    sub_id: str,
    chapter_id: str,
    content_type: str = "notes",
    limit: int = 15,
    base_url: str = BASE_URL,
) -> str:
    if not batch_id or not sub_id or not chapter_id:
        return "chapter_contents ke liye batch_id, sub_id aur chapter_id chahiye."
    ctype = (content_type or "notes").lower().strip()
    if ctype == "dpp":
        ok, data = _api_req(
            "GET",
            "/v3/test-service/tests/new-dpp-list",
            {"page": 1, "limit": limit, "batchId": batch_id, "batchSubjectId": sub_id, "chapterId": chapter_id, "dppType": "ALL"},
            base_url=base_url,
        )
    else:
        ok, data = _api_req(
            "GET",
            f"/batch-service/v3/batch-subject-schedules/{batch_id}/subject/{sub_id}/contents",
            {"skip": 0, "limit": limit, "contentType": ctype.upper(), "tagId": chapter_id, "contentFilter": "ALL"},
            base_url=base_url,
        )
    if not ok:
        return str(data)
    items = data.get("data") or []
    if not items:
        return f"Is chapter mein koi '{ctype}' content nahi mila."
    lines = [f"Chapter {ctype.upper()} ({len(items)} items):"]
    for i, item in enumerate(items[:12], 1):
        inner = item.get("data") if isinstance(item.get("data"), dict) else item
        title = inner.get("topic") or inner.get("name") or inner.get("title") or f"Item {i}"
        hw = (inner.get("homeworkIds") or [{}])[0] if inner.get("homeworkIds") else {}
        atts = hw.get("attachmentIds") or []
        url = (atts[-1].get("baseUrl", "") + atts[-1].get("key", "")) if atts else ""
        lines.append(f"{i}. {title}" + (f" -> {url}" if url else ""))
    return "\n".join(lines)


def get_announcements(batch_id: str, page: int = 1, base_url: str = BASE_URL) -> str:
    if not batch_id:
        return "Announcement ke liye batch_id chahiye (pehle 'list_batches' chalao)."
    ok, data = _api_req("GET", f"/v1/batches/{batch_id}/announcement/v2", {"page": page}, base_url=base_url)
    if not ok:
        return str(data)
    items = data.get("data") or []
    if not items:
        return "Is batch mein koi announcement nahi hai."
    lines = ["Latest PW Announcements:"]
    for i, a in enumerate(items[:5], 1):
        head = a.get("heading") or ""
        txt = str(a.get("announcement") or "").strip().replace("\n", " ")[:140]
        lines.append(f"{i}. {head + ': ' if head else ''}{txt}")
    return "\n".join(lines)


def get_dashboard_stats(batch_id: str, base_url: str = BASE_URL) -> str:
    if not batch_id:
        return "Stats ke liye batch_id chahiye (pehle 'list_batches' chalao)."
    ok, data = _api_req("GET", "/v3/performance/lecture", {"batchId": batch_id}, base_url=base_url)
    if not ok:
        return str(data)
    d = data.get("data") or {}
    return (
        f"PW Batch Stats: Chapters Done={d.get('completedChapter', 0)}, "
        f"Lectures Done={d.get('completedLectures', 0)}/{d.get('totalLectures', 0)}, "
        f"Watch Time={d.get('totalWatchTime', 0)}"
    )


def get_recent_lectures(days: int = 7, base_url: str = BASE_URL) -> str:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000")
    ok, data = _api_req("GET", "/v3/video-stats/recent-watch", {"modifiedAt": since}, base_url=base_url)
    if not ok:
        return str(data)
    items = data.get("data") or []
    if not items:
        return f"Pichle {days} din mein koi recent PW lecture nahi mila."
    lines = ["Recent Watched PW Lectures:"]
    for i, lec in enumerate(items[:5], 1):
        topic = lec.get("topic") or lec.get("title") or lec.get("typeId") or "Lecture"
        batch = (lec.get("batchDetail") or {}).get("name") or ""
        lines.append(f"{i}. {topic}" + (f" ({batch})" if batch else ""))
    return "\n".join(lines)


def download_file(url: str, filename: Optional[str] = None) -> str:
    if not url or not url.startswith("http"):
        return "Valid HTTP/HTTPS download URL chahiye."
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r'[<>:"/\\|?*]', "_", filename or Path(urllib.parse.urlparse(url).path).name or f"PW_{int(datetime.now().timestamp())}.pdf")
    dest = DOWNLOAD_DIR / safe_name
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30.0) as resp:
            dest.write_bytes(resp.read())
        return f"Downloaded successfully: {dest}"
    except Exception as e:
        return f"Download failed: {e}"


def download_video_hls(stream_url: str, name: str = "PW_Lecture") -> str:
    """Ported from pw-video-downloader (dpwv.sh) using local ffmpeg."""
    if not stream_url or not stream_url.startswith("http"):
        return "Valid PW HLS/video stream URL chahiye."
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return "ffmpeg installed nahi hai (winget install Gyan.FFmpeg chalao video download ke liye)."
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[<>:"/\\|?*]', "_", name).strip() or "PW_Lecture"
    out_file = DOWNLOAD_DIR / f"{safe}.mp4"
    target_url = stream_url
    if ".m3u8" not in stream_url and len(stream_url) >= 74:
        target_url = stream_url[:74].rstrip("/") + "/hls/720/master.m3u8"
    cmd = [
        ffmpeg, "-y", "-protocol_whitelist", "file,http,https,tcp,tls,crypto",
        "-i", target_url, "-c:v", "copy", "-c:a", "copy", str(out_file),
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(cmd, creationflags=flags)
    return f"Started background ffmpeg download -> {out_file}"
