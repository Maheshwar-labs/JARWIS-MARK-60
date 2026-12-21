"""
core/repw_tracker.py — Complete Cross-Platform rePW Port for Jarvis (v5.8).

Ports every feature from `rePW-main` into Jarvis (Windows primary + macOS + Linux):
  1. Study Time, Category Breakdown (lectures/dpps/notes), Hourly Activity & Speed Time-Saved
  2. 30-Minute Streak Rule (1800s/day), Daily Average, Best Day & Peak Active Hour
  3. TrueTime Floating Overlay Pill (#pw-truetime-timer) + Auto-Hide Cursor (2.5s when playing)
  4. rePW Smart Dark Mode (pw.live non-watch pages with media/image un-inversion)
  5. Timeline Slide Lightbox (#pw-truetime-lightbox) & Direct Timeline Slide Download
  6. DRM-Safe Screenshot Capture via CDP Page.captureScreenshot
"""
from __future__ import annotations

import base64
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from core.pw_cdp_bridge import cdp_eval_js, cdp_list_pw_tabs, cdp_send_command

STATE_FILE = Path("config/repw_study_stats.json")
STREAK_MIN_SECONDS = 1800  # 30 minutes minimum per active study day


def _today_iso(dt: Optional[datetime] = None) -> str:
    return (dt or datetime.now()).strftime("%Y-%m-%d")


def _slides_dir() -> Path:
    desk = Path.home() / "Desktop"
    base = desk if desk.exists() else Path.home()
    out = base / "PW_Slides"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _default_state() -> dict[str, Any]:
    return {
        "total_study_seconds": 0.0,
        "total_time_saved_seconds": 0.0,
        "detailed_study_time": {"lectures": 0.0, "notes": 0.0, "dpps": 0.0, "other": 0.0},
        "daily_history": {},
        "daily_saved_history": {},
        "daily_category_history": {},
        "hourly_history": {},
        "last_heartbeat_ts": 0.0,
        "last_video_time": None,
        "last_playback_rate": 1.0,
    }


def load_repw_state() -> dict[str, Any]:
    state = _default_state()
    if not STATE_FILE.exists():
        return state
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for k, v in raw.items():
                if k in state:
                    state[k] = v
    except Exception:
        pass
    for k in ("total_study_seconds", "total_time_saved_seconds", "last_heartbeat_ts", "last_playback_rate"):
        try:
            val = float(state.get(k) or 0.0)
            state[k] = 0.0 if (val != val) else val
        except Exception:
            state[k] = 0.0
    for cat in ("lectures", "notes", "dpps", "other"):
        try:
            v = float(state["detailed_study_time"].get(cat) or 0.0)
            state["detailed_study_time"][cat] = 0.0 if (v != v) else v
        except Exception:
            state["detailed_study_time"][cat] = 0.0
    return state


def save_repw_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _fmt_hms(sec: float) -> str:
    s = max(0, int(sec or 0))
    h, rem = divmod(s, 3600)
    m, ss = divmod(rem, 60)
    if h > 0:
        return f"{h}h {m}m {ss}s"
    if m > 0:
        return f"{m}m {ss}s"
    return f"{ss}s"


def _fmt_hm(sec: float) -> str:
    s = max(0, int(sec or 0))
    h, m = divmod(s, 3600)
    m //= 60
    return f"{h}h {m}m" if h > 0 else f"{m}m"


def record_study_tick(
    seconds_elapsed: float = 5.0,
    category: str = "lectures",
    speed_saved_seconds: Optional[float] = None,
    playback_rate: Optional[float] = None,
    video_time: Optional[float] = None,
) -> dict[str, Any]:
    state = load_repw_state()
    now = datetime.now()
    now_ts = time.time()
    iso = _today_iso(now)
    hr = str(now.hour)
    cat = category if category in ("lectures", "notes", "dpps") else "other"

    elapsed = max(0.0, min(300.0, float(seconds_elapsed or 0.0)))
    if elapsed > 0 and (now_ts - float(state.get("last_heartbeat_ts") or 0.0) >= 2.0 or speed_saved_seconds is not None):
        state["total_study_seconds"] = float(state["total_study_seconds"]) + elapsed
        state["detailed_study_time"][cat] = float(state["detailed_study_time"].get(cat) or 0.0) + elapsed

        daily = state["daily_history"]
        daily[iso] = float(daily.get(iso) or 0.0) + elapsed

        dcat = state["daily_category_history"].setdefault(iso, {"lectures": 0.0, "notes": 0.0, "dpps": 0.0, "other": 0.0})
        dcat[cat] = float(dcat.get(cat) or 0.0) + elapsed

        hourly = state["hourly_history"].setdefault(iso, {})
        hourly[hr] = float(hourly.get(hr) or 0.0) + elapsed

        state["last_heartbeat_ts"] = now_ts

    saved = 0.0
    if speed_saved_seconds is not None:
        saved = max(0.0, float(speed_saved_seconds))
    elif video_time is not None and state.get("last_video_time") is not None:
        dv = float(video_time) - float(state["last_video_time"])
        rate = float(playback_rate or state.get("last_playback_rate") or 1.0)
        if 0.0 < dv < 60.0 and rate > 1.0:
            saved = max(0.0, dv - (dv / rate))

    if video_time is not None:
        state["last_video_time"] = float(video_time)
    if playback_rate is not None:
        state["last_playback_rate"] = float(playback_rate)

    if saved > 0:
        state["total_time_saved_seconds"] = float(state["total_time_saved_seconds"]) + saved
        dsav = state["daily_saved_history"]
        dsav[iso] = float(dsav.get(iso) or 0.0) + saved

    save_repw_state(state)
    return {
        "ok": True,
        "date": iso,
        "today_seconds": state["daily_history"].get(iso, 0.0),
        "today_saved_seconds": state["daily_saved_history"].get(iso, 0.0),
        "streak_qualified_today": state["daily_history"].get(iso, 0.0) >= STREAK_MIN_SECONDS,
    }


def sync_live_pw_telemetry() -> dict[str, Any]:
    tabs = cdp_list_pw_tabs()
    if not tabs:
        return {"ok": False, "reason": "No active PW tab on CDP"}
    res = cdp_eval_js(
        """
        (() => {
          const v = document.querySelector('video.vjs-tech') || document.querySelector('video');
          const u = location.href || '';
          let cat = 'other';
          if (u.includes('/watch') || u.includes('streamfiles.eu.org')) cat = 'lectures';
          else if (u.includes('/practice-v2')) cat = 'dpps';
          else if (u.includes('/study-v2/notes')) cat = 'notes';
          if (!v) return { has_video: false, category: cat };
          return {
            has_video: true,
            paused: !!v.paused,
            ended: !!v.ended,
            currentTime: Number(v.currentTime || 0),
            duration: Number(v.duration || 0),
            playbackRate: Number(v.playbackRate || 1.0),
            category: cat
          };
        })()
        """,
        timeout=3.0,
    )
    val = (res or {}).get("result", {}).get("result", {}).get("value")
    if not isinstance(val, dict):
        return {"ok": False, "reason": "Could not read live PW telemetry"}

    cat = str(val.get("category") or "other")
    if val.get("has_video") and not val.get("paused") and not val.get("ended"):
        record_study_tick(
            seconds_elapsed=5.0,
            category=cat,
            playback_rate=val.get("playbackRate"),
            video_time=val.get("currentTime"),
        )
        return {"ok": True, "active": True, **val}
    return {"ok": True, "active": False, **val}


def get_repw_analytics(target_date: Optional[str] = None) -> str:
    state = load_repw_state()
    now = datetime.now()
    today_iso = _today_iso(now)
    day_iso = target_date or today_iso

    daily = state["daily_history"]
    saved_daily = state["daily_saved_history"]
    cat_daily = state["daily_category_history"]
    hourly_hist = state["hourly_history"]

    today_sec = float(daily.get(today_iso) or 0.0)
    day_sec = float(daily.get(day_iso) or 0.0)
    saved_today = float(saved_daily.get(today_iso) or 0.0)
    saved_total = float(state["total_time_saved_seconds"] or 0.0)
    total_sec = float(state["total_study_seconds"] or 0.0)

    streak = 0
    active_days = 0
    best_sec = 0.0
    best_iso = "--"
    all_recorded_sec = 0.0
    for d_str, sec in daily.items():
        s_val = float(sec or 0.0)
        all_recorded_sec += s_val
        if s_val >= STREAK_MIN_SECONDS:
            active_days += 1
            if s_val > best_sec:
                best_sec = s_val
                best_iso = d_str

    check_dt = now
    if today_sec < STREAK_MIN_SECONDS:
        check_dt = now - timedelta(days=1)
    while True:
        c_iso = _today_iso(check_dt)
        if float(daily.get(c_iso) or 0.0) >= STREAK_MIN_SECONDS:
            streak += 1
            check_dt -= timedelta(days=1)
        else:
            break

    hour_totals = [0.0] * 24
    for _, h_map in hourly_hist.items():
        if isinstance(h_map, dict):
            for h_str, h_sec in h_map.items():
                try:
                    idx = int(h_str)
                    if 0 <= idx < 24:
                        hour_totals[idx] += float(h_sec or 0.0)
                except Exception:
                    pass

    best_hr = -1
    max_hr_val = 0.0
    for i in range(24):
        if hour_totals[i] > max_hr_val:
            max_hr_val = hour_totals[i]
            best_hr = i

    if best_hr == -1:
        peak_hour_str = "--:--"
    else:
        ampm = "PM" if best_hr >= 12 else "AM"
        h12 = best_hr % 12 or 12
        peak_hour_str = f"{h12}:00 {ampm}"

    daily_avg_sec = (all_recorded_sec / active_days) if active_days > 0 else 0.0
    eff_pct = int(round((saved_total / total_sec) * 100)) if total_sec > 0 else 0

    rem_streak_sec = max(0.0, STREAK_MIN_SECONDS - today_sec)
    streak_status = (
        f"ACTIVE ({streak} day streak — 30m goal met today!)"
        if today_sec >= STREAK_MIN_SECONDS
        else f"{streak} day streak ({_fmt_hm(rem_streak_sec)} more needed today for 30m streak)"
    )

    c_break = cat_daily.get(day_iso) or state["detailed_study_time"]
    lec_s = float(c_break.get("lectures") or 0.0)
    dpp_s = float(c_break.get("dpps") or 0.0)
    not_s = float(c_break.get("notes") or 0.0)

    lines = [
        f"📊 rePW Study Analytics ({day_iso}):",
        f"• Today's Study Time : {_fmt_hms(today_sec)} (Selected day: {_fmt_hms(day_sec)})",
        f"• Streak (30m rule)  : {streak_status} | Active Days: {active_days} | Best: {_fmt_hm(best_sec)} ({best_iso})",
        f"• Insights & Speed   : Daily Avg {_fmt_hm(daily_avg_sec)} | Peak Hour {peak_hour_str} | Efficiency {eff_pct}%",
        f"• Time Saved (Speed) : Today {_fmt_hms(saved_today)} | All-Time {_fmt_hms(saved_total)}",
        f"• All-Time Total     : {_fmt_hms(total_sec)}",
        f"• Breakdown ({day_iso}) : Lectures {_fmt_hm(lec_s)} | DPPs {_fmt_hm(dpp_s)} | Notes {_fmt_hm(not_s)}",
    ]
    return "\n".join(lines)


def toggle_repw_truetime_overlay(enabled: Optional[bool] = None) -> str:
    """Inject or toggle rePW's TrueTime floating pill (#pw-truetime-timer) with speed & capture controls."""
    if not cdp_list_pw_tabs():
        return "No active PW tab on CDP (port 9222/9223) found."
    force_js = "null" if enabled is None else ("true" if enabled else "false")
    res = cdp_eval_js(
        f"""
        (() => {{
          const force = {force_js};
          const v = document.querySelector('video.vjs-tech') || document.querySelector('video');
          let pill = document.getElementById('pw-truetime-timer');
          const want = force === null ? (!pill || pill.style.display === 'none') : !!force;
          if (!want) {{
            if (pill) pill.style.display = 'none';
            return {{ ok: true, msg: 'rePW TrueTime overlay hidden.' }};
          }}
          if (!v) return {{ ok: false, msg: 'Open a PW lecture video first to show TrueTime overlay.' }};
          if (!pill) {{
            const host = document.querySelector('.player-header') || v.parentElement || document.body;
            pill = document.createElement('div');
            pill.id = 'pw-truetime-timer';
            pill.style.cssText = 'position:fixed;top:70px;left:20px;display:inline-flex;align-items:center;gap:8px;background:rgba(17,24,39,0.88);backdrop-filter:blur(8px);color:#F3F4F6;font-family:Inter,system-ui,sans-serif;font-size:13px;font-weight:600;padding:5px 10px;border-radius:9999px;border:1px solid rgba(255,255,255,0.12);z-index:99999;user-select:none;';
            const txt = document.createElement('span');
            txt.id = 'pw-truetime-text';
            const mkBtn = (label, fn) => {{
              const b = document.createElement('button');
              b.textContent = label;
              b.style.cssText = 'background:rgba(255,255,255,0.12);border:none;color:#F3F4F6;border-radius:9999px;padding:2px 8px;cursor:pointer;font-size:12px;font-weight:600;';
              b.onclick = (e) => {{ e.stopPropagation(); fn(); }};
              return b;
            }};
            const minusB = mkBtn('-', () => {{ v.playbackRate = Math.max(0.25, Math.round((v.playbackRate - 0.25)*100)/100); }});
            const spdSp = document.createElement('span');
            spdSp.id = 'pw-truetime-speed';
            spdSp.style.fontVariantNumeric = 'tabular-nums';
            const plusB = mkBtn('+', () => {{ v.playbackRate = Math.min(4.0, Math.round((v.playbackRate + 0.25)*100)/100); }});
            pill.append(txt, minusB, spdSp, plusB);
            host.appendChild(pill);
          }}
          pill.style.display = 'inline-flex';
          const fmt = (sec) => {{
            if (!isFinite(sec) || sec < 0) return '00:00:00';
            const s = Math.floor(sec);
            return [Math.floor(s/3600), Math.floor((s%3600)/60), s%60].map(n => String(n).padStart(2,'0')).join(':');
          }};
          const refresh = () => {{
            if (!v.duration) return;
            const rate = v.playbackRate || 1.0;
            const left = Math.max(0, (v.duration - v.currentTime) / rate);
            const fin = new Date(Date.now() + left * 1000).toLocaleTimeString([], {{ hour: '2-digit', minute: '2-digit' }});
            const tEl = document.getElementById('pw-truetime-text');
            const sEl = document.getElementById('pw-truetime-speed');
            if (tEl) tEl.textContent = `True Time Left: ${{fmt(left)}} (Finish on ${{fin}})`;
            if (sEl) sEl.textContent = `${{rate.toFixed(2)}}x`;
          }};
          refresh();
          if (!v.__repwTrueTimeBound) {{
            v.__repwTrueTimeBound = true;
            v.addEventListener('timeupdate', refresh);
            v.addEventListener('ratechange', refresh);
          }}
          return {{ ok: true, msg: 'rePW TrueTime overlay active on PW player.' }};
        }})()
        """,
        timeout=3.0,
    )
    val = (res or {}).get("result", {}).get("result", {}).get("value")
    return str((val or {}).get("msg") or "TrueTime overlay toggled.")


def toggle_repw_cursor_autohide(enabled: Optional[bool] = None) -> str:
    """Enable/disable rePW auto-hide cursor & overlay after 2.5s when playing."""
    if not cdp_list_pw_tabs():
        return "No active PW tab on CDP (port 9222/9223) found."
    force_js = "null" if enabled is None else ("true" if enabled else "false")
    res = cdp_eval_js(
        f"""
        (() => {{
          const force = {force_js};
          const want = force === null ? !window.__repwAutoHide : !!force;
          window.__repwAutoHide = want;
          let st = document.getElementById('pw-repw-autohide-css');
          if (!st) {{
            st = document.createElement('style');
            st.id = 'pw-repw-autohide-css';
            st.textContent = 'body.pw-hide-cursor, body.pw-hide-cursor * {{ cursor: none !important; }}';
            document.head.appendChild(st);
          }}
          if (!want) {{
            document.body.classList.remove('pw-hide-cursor');
            return {{ ok: true, msg: 'rePW cursor auto-hide DISABLED.' }};
          }}
          if (!window.__repwAutoHideBound) {{
            window.__repwAutoHideBound = true;
            let tm = null;
            const wake = () => {{
              document.body.classList.remove('pw-hide-cursor');
              const pill = document.getElementById('pw-truetime-timer');
              if (pill && pill.style.display !== 'none') {{ pill.style.opacity = '1'; pill.style.visibility = 'visible'; }}
              clearTimeout(tm);
              if (!window.__repwAutoHide) return;
              const vid = document.querySelector('video.vjs-tech') || document.querySelector('video');
              if (vid && vid.paused) return;
              tm = setTimeout(() => {{
                if (!window.__repwAutoHide) return;
                document.body.classList.add('pw-hide-cursor');
                if (pill && pill.style.display !== 'none') {{ pill.style.opacity = '0'; pill.style.visibility = 'hidden'; }}
              }}, 2500);
            }};
            document.addEventListener('mousemove', wake);
            document.addEventListener('mouseenter', wake);
          }}
          return {{ ok: true, msg: 'rePW cursor auto-hide ENABLED (2.5s idle while playing).' }};
        }})()
        """,
        timeout=3.0,
    )
    val = (res or {}).get("result", {}).get("result", {}).get("value")
    return str((val or {}).get("msg") or "Cursor auto-hide toggled.")


def toggle_repw_smart_dark_mode(enabled: Optional[bool] = None) -> str:
    """Apply rePW smart dark mode (invert+hue-rotate with media/image un-inversion)."""
    if not cdp_list_pw_tabs():
        return "No active PW tab on CDP (port 9222/9223) found."
    force_js = "null" if enabled is None else ("true" if enabled else "false")
    res = cdp_eval_js(
        f"""
        (() => {{
          const force = {force_js};
          const id = 'pw-repw-smart-dark-css';
          let st = document.getElementById(id);
          const want = force === null ? !st : !!force;
          if (!want) {{
            if (st) st.remove();
            return {{ ok: true, msg: 'rePW Smart Dark Mode OFF.' }};
          }}
          if (!st) {{
            st = document.createElement('style');
            st.id = id;
            st.textContent = `
              html {{ filter: invert(1) hue-rotate(180deg) brightness(0.95) contrast(0.9) !important; background: #ffffff !important; }}
              img:not([src*="logo"]):not([alt*="logo"]):not([class*="logo"]),
              video, canvas, iframe, picture, .pw-lightbox-btn, .pw-download-btn, [style*="background-image"] {{
                filter: invert(1) hue-rotate(180deg) !important;
              }}
            `;
            document.head.appendChild(st);
          }}
          return {{ ok: true, msg: 'rePW Smart Dark Mode ON (images & video un-inverted).' }};
        }})()
        """,
        timeout=3.0,
    )
    val = (res or {}).get("result", {}).get("result", {}).get("value")
    return str((val or {}).get("msg") or "Smart dark mode toggled.")


def open_repw_slide_lightbox() -> str:
    """Open rePW full-screen lightbox (#pw-truetime-lightbox) for active/first timeline slide."""
    if not cdp_list_pw_tabs():
        return "No active PW tab on CDP (port 9222/9223) found."
    res = cdp_eval_js(
        """
        (() => {
          const old = document.getElementById('pw-truetime-lightbox');
          if (old) old.remove();
          const els = Array.from(document.querySelectorAll('div[id^="timeline-"]'));
          const hit = els.find(el => el.style && el.style.backgroundImage && el.style.backgroundImage !== 'none');
          if (!hit) return { ok: false, msg: 'No timeline slide thumbnail found on current PW lecture.' };
          const box = document.createElement('div');
          box.id = 'pw-truetime-lightbox';
          box.style.cssText = `position:fixed;inset:0;background:rgba(0,0,0,0.92) ${hit.style.backgroundImage} center/contain no-repeat;z-index:999999;cursor:zoom-out;`;
          const tip = document.createElement('div');
          tip.textContent = 'Click anywhere or press Escape to close';
          tip.style.cssText = 'position:fixed;bottom:20px;left:50%;transform:translateX(-50%);color:#fff;background:rgba(0,0,0,0.6);padding:8px 16px;border-radius:20px;font-family:Inter,sans-serif;font-size:13px;';
          box.appendChild(tip);
          const closeFn = () => {{ box.remove(); document.removeEventListener('keydown', onKey); }};
          const onKey = (e) => {{ if (e.key === 'Escape') closeFn(); }};
          box.addEventListener('click', closeFn);
          document.addEventListener('keydown', onKey);
          document.body.appendChild(box);
          return { ok: true, msg: 'Opened rePW slide lightbox (press Esc or click to close).' };
        }})()
        """,
        timeout=3.0,
    )
    val = (res or {}).get("result", {}).get("result", {}).get("value")
    return str((val or {}).get("msg") or "Lightbox action completed.")


def download_repw_timeline_slide() -> str:
    """Download direct slide image URL from timeline thumbnail into Desktop/PW_Slides."""
    if not cdp_list_pw_tabs():
        return "No active PW tab on CDP (port 9222/9223) found."
    res = cdp_eval_js(
        """
        (() => {
          const els = Array.from(document.querySelectorAll('div[id^="timeline-"]'));
          const hit = els.find(el => el.style && el.style.backgroundImage && el.style.backgroundImage !== 'none');
          if (!hit) return { ok: false, msg: 'No timeline slide image found.' };
          const rawUrl = hit.style.backgroundImage.replace(/^url\\(['\"]?/, '').replace(/['\"]?\\)$/, '');
          let absUrl = rawUrl;
          try { absUrl = new URL(rawUrl, location.href).href; } catch (_) {}
          return { ok: true, url: absUrl };
        })()
        """,
        timeout=3.0,
    )
    val = (res or {}).get("result", {}).get("result", {}).get("value") or {}
    if not val.get("ok") or not val.get("url"):
        return str(val.get("msg") or "Could not extract timeline slide URL.")
    import urllib.request
    out_path = _slides_dir() / f"PW_Slide_{int(time.time())}.png"
    try:
        req = urllib.request.Request(str(val["url"]), headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.pw.live/"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            out_path.write_bytes(resp.read())
        return f"Downloaded rePW slide: {out_path}"
    except Exception as e:
        return f"Slide download failed: {e}"


def capture_drm_safe_slide() -> str:
    """Capture clean slide/tab screenshot via CDP Page.captureScreenshot (bypasses DRM canvas black screens)."""
    tabs = cdp_list_pw_tabs()
    if not tabs:
        return "No active PW tab on CDP (port 9222/9223) found for DRM-safe slide capture."

    meta_res = cdp_eval_js(
        """
        (() => {
          const v = document.querySelector('video.vjs-tech') || document.querySelector('video');
          const t = v && isFinite(v.currentTime) ? Math.max(0, Math.floor(v.currentTime)) : 0;
          const h = String(Math.floor(t / 3600)).padStart(2, '0');
          const m = String(Math.floor((t % 3600) / 60)).padStart(2, '0');
          const s = String(t % 60).padStart(2, '0');
          let title = (document.title || 'PW_Slide').split('|')[0].split('-')[0].trim();
          if (title.toLowerCase().includes('pw video player')) title = 'PW_Lecture';
          title = title.replace(/[\\/:*?"<>|\r\n]+/g, '_').slice(0, 50) || 'PW_Slide';
          return { title, ts: `${h}-${m}-${s}` };
        })()
        """,
        timeout=3.0,
    )
    info = (meta_res or {}).get("result", {}).get("result", {}).get("value") or {}
    title = str(info.get("title") or "PW_Slide")
    ts_str = str(info.get("ts") or datetime.now().strftime("%H-%M-%S"))

    snap = cdp_send_command("Page.captureScreenshot", {"format": "png", "fromSurface": True}, timeout=6.0)
    b64_data = (snap or {}).get("result", {}).get("data")
    if not b64_data:
        return "CDP Page.captureScreenshot failed — ensure PW tab is visible and unlocked."

    out_dir = _slides_dir() / title
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"PW_Slide_{ts_str}.png"
    out_path.write_bytes(base64.b64decode(b64_data))
    record_study_tick(seconds_elapsed=0.0, category="notes")
    return f"DRM-safe slide captured: {out_path}"
