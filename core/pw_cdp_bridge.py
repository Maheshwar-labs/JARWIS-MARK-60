"""
core/pw_cdp_bridge.py — Physics Wallah Live Browser CDP Engine (v4.0 PRO).

Features:
  - Production zero-dependency RFC-6455 WebSocket client (handles fragmented frames,
    extended 16/64-bit lengths, ping/pong, close frames, and CDP exceptionDetails).
  - Smart PW Tab Priority: automatically prefers active `/watch` lecture tabs over
    batch listing tabs when multiple PW tabs are open.
  - Auto-extracts PW Bearer token from localStorage (`TOKEN` / `token`) and caches it.
  - Complete JS/WebAudio Engine ported from Enhancer-for-PW, PenPencil-Player, and
    PW-Study-Extension:
      * Smart Video.js / Shadow DOM / PiP detector (ignores /admin/*.mp4 promo ads)
      * Playback & Seek: play, pause, play_pause, forward, rewind, seek_time, seek_percent,
        restart, status (time left & real clock finish time)
      * Speed: 0.25x-4.0x exact, speed_up, speed_down, speed_reset
      * WebAudio Graph: 500% soft-clipped Volume Booster, -12dB Ear Protection compressor,
        RMS-to-dB Skip Silence auto-speedup
      * Video.js / VHS Quality Lock: 240p / 360p / 480p / 720p / 1080p / auto
      * Distraction & UI: fullscreen, skip_promo, close_poll, focus_mode, dark_mode,
        enable_right_click, hide_timestamps, auto_pause, toggle_notes/timeline/doubt/chat, quick_exit
      * Study Power Tools: native_pdf (?pdf= base64/URI decoder), download_class_notes,
        get_timelines, jump_to_topic (by keyword!), copy_current_slide (binary search API),
        open_recent_lecture, screenshot (canvas board capture)
"""

from __future__ import annotations

import base64
import json
import os
import re
import socket
import struct
import time
import urllib.request
from typing import Any, Optional

PW_DOMAINS = ("pw.live", "penpencil.co", "penpencil.xyz", "pwnet.in")
CDP_PORTS = (9222, 9223)


def cdp_list_pw_tabs(ports: tuple[int, ...] = CDP_PORTS) -> list[dict[str, Any]]:
    """Return all open Physics Wallah page tabs across CDP ports, lecture (/watch) tabs first."""
    found: list[dict[str, Any]] = []
    for port in ports:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=0.6) as resp:
                tabs = json.loads(resp.read().decode("utf-8", errors="ignore"))
            for tab in tabs:
                url = str(tab.get("url") or "").lower()
                if tab.get("type") == "page" and tab.get("webSocketDebuggerUrl") and any(d in url for d in PW_DOMAINS):
                    t_copy = dict(tab)
                    t_copy["_cdp_port"] = port
                    found.append(t_copy)
        except Exception:
            continue

    def _priority(t: dict[str, Any]) -> int:
        u = str(t.get("url") or "").lower()
        if any(k in u for k in ("/watch", "/lecture", "/player", "/video", "scheduleid=", "childid=")):
            return 0
        if "/notes" in u or "pdf=" in u:
            return 1
        return 2

    found.sort(key=_priority)
    return found


def cdp_find_pw_tab(ports: tuple[int, ...] = CDP_PORTS) -> Optional[dict[str, Any]]:
    tabs = cdp_list_pw_tabs(ports=ports)
    return tabs[0] if tabs else None


def _ws_send_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    mask = os.urandom(4)
    length = len(payload)
    frame = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        frame.append(0x80 | length)
    elif length < 65536:
        frame.append(0x80 | 126)
        frame.extend(struct.pack("!H", length))
    else:
        frame.append(0x80 | 127)
        frame.extend(struct.pack("!Q", length))
    frame.extend(mask)
    frame.extend(bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))
    sock.sendall(bytes(frame))


def cdp_eval_js_on_ws(ws_url: str, js_code: str, timeout: float = 5.0) -> Optional[dict[str, Any]]:
    """Low-level RFC-6455 WebSocket Runtime.evaluate call (handles fragmentation, pings, errors)."""
    m = re.match(r"^ws://([^:/]+):(\d+)(/.*)$", ws_url)
    if not m:
        return None
    host, port_s, path = m.group(1), int(m.group(2)), m.group(3)

    sock = socket.create_connection((host, port_s), timeout=timeout)
    sock.settimeout(timeout)
    try:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port_s}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(req.encode("ascii"))

        hdr = b""
        while b"\r\n\r\n" not in hdr:
            chunk = sock.recv(4096)
            if not chunk:
                return None
            hdr += chunk
        hdr_end = hdr.index(b"\r\n\r\n") + 4
        buf = bytearray(hdr[hdr_end:])

        payload = json.dumps({
            "id": 1,
            "method": "Runtime.evaluate",
            "params": {"expression": js_code, "returnByValue": True, "awaitPromise": True},
        }).encode("utf-8")
        _ws_send_frame(sock, 0x1, payload)

        frag_buf = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            while len(buf) >= 2:
                b1, b2 = buf[0], buf[1]
                fin = bool(b1 & 0x80)
                opcode = b1 & 0x0F
                masked = bool(b2 & 0x80)
                plen = b2 & 0x7F
                idx = 2
                if plen == 126:
                    if len(buf) < 4:
                        break
                    plen = struct.unpack("!H", buf[2:4])[0]
                    idx = 4
                elif plen == 127:
                    if len(buf) < 10:
                        break
                    plen = struct.unpack("!Q", buf[2:10])[0]
                    idx = 10
                mask_len = 4 if masked else 0
                if len(buf) < idx + mask_len + plen:
                    break
                if masked:
                    mkey = buf[idx:idx + 4]
                    raw_data = buf[idx + 4:idx + 4 + plen]
                    data = bytes(b ^ mkey[i % 4] for i, b in enumerate(raw_data))
                else:
                    data = bytes(buf[idx:idx + plen])
                del buf[:idx + mask_len + plen]

                if opcode == 0x9:  # Ping -> send Pong
                    _ws_send_frame(sock, 0xA, data)
                    continue
                if opcode == 0x8:  # Close
                    return None
                if opcode in (0x1, 0x0):  # Text or Continuation
                    frag_buf.extend(data)
                    if not fin:
                        continue
                    text_msg = bytes(frag_buf).decode("utf-8", errors="ignore")
                    frag_buf.clear()
                    msg = json.loads(text_msg)
                    if msg.get("id") == 1:
                        res_obj = msg.get("result") or {}
                        if "exceptionDetails" in res_obj:
                            exc = res_obj["exceptionDetails"]
                            desc = (exc.get("exception") or {}).get("description") or exc.get("text") or "JS error"
                            return {"ok": False, "msg": f"PW page JS error: {str(desc)[:180]}"}
                        val = (res_obj.get("result") or {}).get("value")
                        return val if isinstance(val, dict) else {"ok": True, "value": val}
            try:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf.extend(chunk)
            except socket.timeout:
                break
        return None
    except Exception:
        return None
    finally:
        try:
            sock.close()
        except Exception:
            pass


def cdp_eval_js(js_code: str, timeout: float = 5.0, ports: tuple[int, ...] = CDP_PORTS) -> Optional[dict[str, Any]]:
    tabs = cdp_list_pw_tabs(ports=ports)
    if not tabs:
        return None
    last_res: Optional[dict[str, Any]] = None
    for tab in tabs:
        res = cdp_eval_js_on_ws(str(tab["webSocketDebuggerUrl"]), js_code, timeout=timeout)
        if isinstance(res, dict):
            last_res = res
            if res.get("ok"):
                return res
            msg = str(res.get("msg") or "")
            if "No active PW lecture video" not in msg:
                return res
    return last_res


def cdp_browser_fetch(
    method: str,
    url: str,
    body: Optional[dict[str, Any]] = None,
    token: Optional[str] = None,
    timeout: float = 12.0,
    ports: tuple[int, ...] = CDP_PORTS,
) -> Optional[dict[str, Any]]:
    """Execute an API fetch() INSIDE the open pw.live Chrome tab via CDP (bypasses Cloudflare 403)."""
    tab = cdp_find_pw_tab(ports=ports)
    if not tab:
        return None
    m_js = json.dumps(method.upper())
    u_js = json.dumps(url)
    b_js = json.dumps(json.dumps(body)) if body is not None else "null"
    t_js = json.dumps((token or "").replace("Bearer ", "").replace("bearer ", "").strip())
    js = f"""(async () => {{
      try {{
        let tok = {t_js};
        if (!tok) {{
          for (const k of ['TOKEN', 'token', 'pw_token', 'authToken', 'accessToken']) {{
            const v = localStorage.getItem(k);
            if (v && v.length > 20) {{ tok = v.replace(/^Bearer\\s+/i, '').replace(/^"|"$/g, '').trim(); break; }}
          }}
        }}
        if (!tok) {{
          for (let i = 0; i < localStorage.length; i++) {{
            const v = localStorage.getItem(localStorage.key(i)) || '';
            const m = v.match(/eyJ[A-Za-z0-9_-]{{10,}}\\.[A-Za-z0-9_-]{{10,}}\\.[A-Za-z0-9_-]{{10,}}/);
            if (m) {{ tok = m[0]; break; }}
          }}
        }}
        const randId = (localStorage.getItem('randomId') || localStorage.getItem('RANDOM_ID') || '606c4ee7-f122-4445-b517-ce26330db6b0').replace(/^"|"$/g, '');
        const headers = {{
          'accept': '*/*',
          'client-id': '5eb393ee95fab7468a79d189',
          'client-type': 'WEB',
          'client-version': '200',
          'content-type': 'application/json',
          'randomid': randId,
          'x-sdk-version': '0.0.25'
        }};
        if (tok) headers['authorization'] = 'Bearer ' + tok;
        const opts = {{ method: {m_js}, headers, mode: 'cors' }};
        if ({b_js} !== null) opts.body = {b_js};
        const resp = await fetch({u_js}, opts);
        const text = await resp.text();
        let data = null;
        try {{ data = text ? JSON.parse(text) : {{}}; }} catch (_) {{}}
        return {{ ok: resp.ok, status: resp.status, statusText: resp.statusText, data, text: text.slice(0, 400) }};
      }} catch (e) {{
        return {{ ok: false, status: 0, statusText: String(e), data: null, text: '' }};
      }}
    }})()"""
    return cdp_eval_js_on_ws(str(tab["webSocketDebuggerUrl"]), js, timeout=timeout)


def extract_live_token(ports: tuple[int, ...] = CDP_PORTS) -> Optional[str]:
    """Auto-extract PW Bearer token from open browser tab's localStorage (incl. study-v2 JWT scan)."""
    js = r"""(() => {
      const keys = ['TOKEN', 'token', 'pw_token', 'authToken', 'accessToken'];
      for (const k of keys) {
        const v = localStorage.getItem(k);
        if (v && v.length > 20) {
          return { ok: true, token: v.replace(/^Bearer\s+/i, '').replace(/^"|"$/g, '').trim() };
        }
      }
      for (let i = 0; i < localStorage.length; i++) {
        const v = localStorage.getItem(localStorage.key(i)) || '';
        const m = v.match(/eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/);
        if (m) return { ok: true, token: m[0] };
      }
      return { ok: false, token: '' };
    })()"""
    res = cdp_eval_js(js, timeout=2.0, ports=ports)
    if isinstance(res, dict) and res.get("ok") and res.get("token"):
        return str(res["token"])
    return None


# Shared JS prelude injected into PW tab
PW_JS_PRELUDE = r"""
function _pwIsPromo(v) {
  if (!v) return false;
  const src = (v.currentSrc || v.src || '').toLowerCase();
  if (src.includes('/admin/') && src.includes('.mp4')) return true;
  if (v.closest && v.closest('.video-js')) return false;
  let a = v.parentElement;
  for (let d = 0; d < 5 && a; d++, a = a.parentElement) {
    if (a.querySelector && a.querySelector('.video-js')) break;
    if (a.querySelector && a.querySelector('button[aria-label*="advertisement" i], button[aria-label*="close ad" i]')) return true;
  }
  return false;
}
function _pwFindVideo(root = document) {
  if (document.pictureInPictureElement && document.pictureInPictureElement.tagName === 'VIDEO') {
    return document.pictureInPictureElement;
  }
  let vids = Array.from(root.querySelectorAll('video')).filter(v => !_pwIsPromo(v));
  if (!vids.length) {
    const c = root.querySelectorAll('#video-player-container, .video-player-app, [class*="player" i], [id*="player" i]');
    for (const el of c) {
      if (el.shadowRoot) {
        vids = vids.concat(Array.from(el.shadowRoot.querySelectorAll('video')).filter(v => !_pwIsPromo(v)));
      }
    }
  }
  if (!vids.length && root.querySelectorAll) {
    for (const ifr of root.querySelectorAll('iframe')) {
      try {
        const doc = ifr.contentDocument || (ifr.contentWindow && ifr.contentWindow.document);
        if (doc) {
          vids = vids.concat(Array.from(doc.querySelectorAll('video')).filter(v => !_pwIsPromo(v)));
        }
      } catch (_) {}
    }
  }
  if (!vids.length) return null;
  let best = vids[0], bestArea = -1;
  for (const v of vids) {
    const r = v.getBoundingClientRect();
    const area = (r.width || v.videoWidth || 0) * (r.height || v.videoHeight || 0);
    if (area > bestArea) { bestArea = area; best = v; }
  }
  return best;
}
function _pwFmtTime(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h > 0 ? `${h}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}` : `${m}:${String(s).padStart(2,'0')}`;
}
function _pwTimeToSec(t) {
  const parts = String(t || '').trim().split(':').map(x => parseInt(x, 10)).filter(n => !isNaN(n));
  if (parts.length === 3) return parts[0]*3600 + parts[1]*60 + parts[2];
  if (parts.length === 2) return parts[0]*60 + parts[1];
  return parts[0] || 0;
}
function _pwGetToken() {
  for (const k of ['TOKEN', 'token', 'pw_token', 'authToken']) {
    const v = localStorage.getItem(k);
    if (v && v.length > 20) return v.replace(/^Bearer\s+/i, '').replace(/^"|"$/g, '').trim();
  }
  return '';
}
function _pwEnsureAudioGraph(v) {
  if (!v) return null;
  if (v.__pwcGraph && v.__pwcGraph.ctx && v.__pwcGraph.ctx.state !== 'closed') {
    if (v.__pwcGraph.ctx.state === 'suspended') v.__pwcGraph.ctx.resume().catch(() => {});
    return v.__pwcGraph;
  }
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return null;
  const ctx = new Ctx();
  const src = ctx.createMediaElementSource(v);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  const comp = ctx.createDynamicsCompressor();
  comp.threshold.value = 0; comp.knee.value = 0; comp.ratio.value = 1;
  const gain = ctx.createGain();
  gain.gain.value = 1.0;
  const shaper = ctx.createWaveShaper();
  const samples = 4097, curve = new Float32Array(samples), knee = 0.85, kr = 1 - knee;
  for (let i = 0; i < samples; i++) {
    const u = (i * 2) / (samples - 1) - 1;
    const val = u * 5.0, av = Math.abs(val);
    curve[i] = av <= knee ? val : Math.sign(val) * (knee + kr * Math.tanh((av - knee) / kr));
  }
  shaper.curve = curve;
  shaper.oversample = '2x';
  src.connect(analyser);
  analyser.connect(comp);
  comp.connect(gain);
  gain.connect(shaper);
  shaper.connect(ctx.destination);
  if (ctx.state === 'suspended') ctx.resume().catch(() => {});
  v.__pwcGraph = { ctx, src, analyser, comp, gain, shaper };
  return v.__pwcGraph;
}
"""


def parse_timestamp(ts: str) -> Optional[int]:
    if not ts:
        return None
    parts = [p.strip() for p in str(ts).strip().split(":") if p.strip().isdigit()]
    if len(parts) == 1:
        return int(parts[0])
    if len(parts) == 2:
        return int(parts[0]) * 60 + int(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    return None


def build_pw_js(action: str, params: dict[str, Any]) -> str:
    sec = int(params.get("seconds") or 10)
    pct = params.get("percent")
    spd = params.get("speed")
    qual = json.dumps(str(params.get("quality") or "720p").lower().replace("p", ""))
    steps = max(1, int(params.get("steps") or 1))
    enabled = params.get("enabled")
    boost_pct = max(100, min(500, int(params.get("boost_percent") or pct or 200)))
    sil_speed = max(1.5, min(6.0, float(params.get("silence_speed") or 3.5)))
    sil_db = max(-60.0, min(-20.0, float(params.get("threshold_db") or -40.0)))
    topic_q = json.dumps(str(params.get("topic") or "").strip().lower())

    if action == "play_pause":
        body = "if(v.paused){await v.play(); return {ok:true, msg:'PW lecture resumed.'};} else {v.pause(); return {ok:true, msg:'PW lecture paused.'};}"
    elif action == "play":
        body = "await v.play(); return {ok:true, msg:'PW lecture playing.'};"
    elif action == "pause":
        body = "v.pause(); return {ok:true, msg:'PW lecture paused.'};"
    elif action == "forward":
        body = f"v.currentTime = Math.min(v.duration || 1e9, v.currentTime + {sec}); return {{ok:true, msg:'Forwarded {sec}s to ' + _pwFmtTime(v.currentTime)}};"
    elif action == "rewind":
        body = f"v.currentTime = Math.max(0, v.currentTime - {sec}); return {{ok:true, msg:'Rewound {sec}s to ' + _pwFmtTime(v.currentTime)}};"
    elif action == "restart":
        body = "v.currentTime = 0; return {ok:true, msg:'PW lecture restarted from 0:00.'};"
    elif action == "seek_time":
        target = parse_timestamp(str(params.get("timestamp") or ""))
        if target is None:
            target = max(0, int(params.get("seconds") or 0))
        body = f"v.currentTime = Math.max(0, Math.min(v.duration || 1e9, {target})); return {{ok:true, msg:'Jumped to ' + _pwFmtTime(v.currentTime)}};"
    elif action == "seek_percent":
        p_val = max(0, min(100, int(pct if pct is not None else 0)))
        body = f"if(!v.duration) return {{ok:false, msg:'Duration unknown.'}}; v.currentTime = (v.duration * {p_val}) / 100.0; return {{ok:true, msg:'Jumped to {p_val}% (' + _pwFmtTime(v.currentTime) + ').'}};"
    elif action == "set_speed":
        rate = max(0.25, min(10.0, float(spd if spd is not None else 1.5)))
        body = f"v.__pwcBaseSpeed = {rate:.2f}; v.playbackRate = {rate:.2f}; return {{ok:true, msg:'PW speed set to {rate:.2f}x.'}};"
    elif action == "speed_up":
        delta = 0.25 * steps
        body = f"const nr = Math.min(10.0, Math.round((v.playbackRate + {delta}) * 100) / 100); v.__pwcBaseSpeed = nr; v.playbackRate = nr; return {{ok:true, msg:'PW speed increased to ' + nr + 'x.'}};"
    elif action == "speed_down":
        delta = 0.25 * steps
        body = f"const nr = Math.max(0.25, Math.round((v.playbackRate - {delta}) * 100) / 100); v.__pwcBaseSpeed = nr; v.playbackRate = nr; return {{ok:true, msg:'PW speed decreased to ' + nr + 'x.'}};"
    elif action == "speed_reset":
        body = "v.__pwcBaseSpeed = 1.0; v.playbackRate = 1.0; return {ok:true, msg:'PW speed reset to 1.0x.'};"
    elif action == "mute":
        body = "v.muted = !v.muted; return {ok:true, msg: v.muted ? 'PW muted.' : 'PW unmuted.'};"
    elif action == "volume_up":
        dv = 0.1 * steps
        body = f"v.muted = false; v.volume = Math.min(1.0, Math.round((v.volume + {dv}) * 100) / 100); return {{ok:true, msg:'PW volume ' + Math.round(v.volume*100) + '%.'}};"
    elif action == "volume_down":
        dv = 0.1 * steps
        body = f"v.volume = Math.max(0.0, Math.round((v.volume - {dv}) * 100) / 100); return {{ok:true, msg:'PW volume ' + Math.round(v.volume*100) + '%.'}};"
    elif action == "set_volume":
        vol = max(0.0, min(1.0, (float(pct if pct is not None else 80)) / 100.0))
        body = f"v.muted = false; v.volume = {vol:.2f}; return {{ok:true, msg:'PW volume set to {int(vol*100)}%.'}};"
    elif action == "volume_boost":
        force = "true" if (enabled is None or enabled) else "false"
        body = f"""
        const g = _pwEnsureAudioGraph(v);
        if (!g) return {{ok:false, msg:'WebAudio graph unavailable on this stream.'}};
        const mult = {force} ? ({boost_pct} / 100.0) : 1.0;
        g.gain.gain.setTargetAtTime(mult, g.ctx.currentTime, 0.025);
        return {{ok:true, msg: {force} ? 'PW Volume Booster set to {boost_pct}% (soft-clipped).' : 'PW Volume Booster reset to 100%.'}};
        """
    elif action == "ear_protection":
        force = "null" if enabled is None else ("true" if enabled else "false")
        body = f"""
        const g = _pwEnsureAudioGraph(v);
        if (!g) return {{ok:false, msg:'WebAudio graph unavailable.'}};
        const want = {force} === null ? !v.__pwcEarOn : {force};
        v.__pwcEarOn = want;
        const now = g.ctx.currentTime;
        if (want) {{
          g.comp.threshold.setTargetAtTime(-12, now, 0.025);
          g.comp.knee.setTargetAtTime(8, now, 0.025);
          g.comp.ratio.setTargetAtTime(16, now, 0.025);
          g.comp.attack.setTargetAtTime(0.002, now, 0.025);
          g.comp.release.setTargetAtTime(0.12, now, 0.025);
          return {{ok:true, msg:'PW Ear Protection ENABLED (-12dB ceiling).'}};
        }} else {{
          g.comp.threshold.setTargetAtTime(0, now, 0.025);
          g.comp.ratio.setTargetAtTime(1, now, 0.025);
          return {{ok:true, msg:'PW Ear Protection DISABLED.'}};
        }}
        """
    elif action == "skip_silence":
        force = "null" if enabled is None else ("true" if enabled else "false")
        body = f"""
        const want = {force} === null ? !window.__pwcSkipSilenceTimer : {force};
        if (!want) {{
          if (window.__pwcSkipSilenceTimer) {{ clearInterval(window.__pwcSkipSilenceTimer); window.__pwcSkipSilenceTimer = null; }}
          if (v.__pwcBaseSpeed) v.playbackRate = v.__pwcBaseSpeed;
          return {{ok:true, msg:'PW Skip Silence STOPPED.'}};
        }}
        const g = _pwEnsureAudioGraph(v);
        if (!g) return {{ok:false, msg:'Cannot attach Skip Silence analyser.'}};
        if (window.__pwcSkipSilenceTimer) clearInterval(window.__pwcSkipSilenceTimer);
        v.__pwcBaseSpeed = v.__pwcBaseSpeed || v.playbackRate || 1.0;
        const buf = new Float32Array(g.analyser.fftSize);
        let silMs = 0;
        window.__pwcSkipSilenceTimer = setInterval(() => {{
          if (!v || v.paused || v.ended) return;
          g.analyser.getFloatTimeDomainData(buf);
          let sum = 0;
          for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
          const rms = Math.sqrt(sum / buf.length);
          const db = rms > 1e-6 ? 20 * Math.log10(rms) : -100;
          if (db < {sil_db}) {{
            silMs += 100;
            if (silMs >= 500 && Math.abs(v.playbackRate - {sil_speed}) > 0.05) v.playbackRate = {sil_speed};
          }} else {{
            silMs = 0;
            if (Math.abs(v.playbackRate - v.__pwcBaseSpeed) > 0.05) v.playbackRate = v.__pwcBaseSpeed;
          }}
        }}, 100);
        return {{ok:true, msg:'PW Skip Silence ACTIVE (silence -> {sil_speed}x, threshold {sil_db}dB).'}};
        """
    elif action == "set_quality":
        body = f"""
        const want = {qual};
        let applied = false;
        const vjs = window.videojs;
        const players = vjs ? (vjs.getAllPlayers ? vjs.getAllPlayers() : Object.values(vjs.players || {{}})) : [];
        for (const pl of players) {{
          if (pl && typeof pl.qualityLevels === 'function') {{
            const ql = pl.qualityLevels();
            if (ql && ql.length) {{
              for (let i = 0; i < ql.length; i++) {{
                const h = String(ql[i].height || '');
                ql[i].enabled = (want === 'auto') ? true : (h === want);
              }}
              applied = true;
            }}
          }}
        }}
        return {{ok: applied, msg: applied ? 'PW quality locked to ' + (want === 'auto' ? 'Auto' : want + 'p') + '.' : 'Quality levels not exposed on this player yet.'}};
        """
    elif action == "fullscreen":
        body = """
        if (document.fullscreenElement) { await document.exitFullscreen(); return {ok:true, msg:'Exited PW fullscreen.'}; }
        const box = document.getElementById('video-player-container') || v.closest('.video-player-app') || v;
        if (box && box.requestFullscreen) { await box.requestFullscreen(); return {ok:true, msg:'PW entered fullscreen.'}; }
        return {ok:false, msg:'Fullscreen blocked without user gesture.'};
        """
    elif action == "skip_promo":
        body = """
        let skipped = 0;
        for (const pv of document.querySelectorAll('video')) {
          if (_pwIsPromo(pv)) {
            pv.muted = true; pv.playbackRate = 16.0;
            if (pv.duration && isFinite(pv.duration)) pv.currentTime = pv.duration;
            skipped++;
          }
        }
        const closeBtn = document.querySelector('button[aria-label*="advertisement" i], button[aria-label*="close ad" i]');
        if (closeBtn) { closeBtn.click(); skipped++; }
        return {ok:true, msg: skipped ? 'Skipped PW promo ad.' : 'No PW promo ad detected.'};
        """
    elif action == "close_poll":
        body = """
        const sel = 'button[aria-label*="close poll" i], button[aria-label*="close quiz" i], #close-poll-wrapperIcon[aria-label*="poll" i], #close-poll-wrapperIcon[aria-label*="quiz" i]';
        const btn = document.querySelector(sel);
        if (btn) { btn.click(); return {ok:true, msg:'Closed PW poll/quiz popup.'}; }
        return {ok:true, msg:'No active PW poll found.'};
        """
    elif action == "focus_mode":
        force = "null" if enabled is None else ("true" if enabled else "false")
        body = f"""
        const id = 'pwc-master-focus-css';
        let st = document.getElementById(id);
        const want = {force} === null ? !st : {force};
        if (want && !st) {{
          st = document.createElement('style'); st.id = id;
          st.textContent = '.chat-container, [class*="poll" i], [class*="promo" i], .recommendations-panel, [aria-label*="Ask AI" i] {{ display: none !important; }}';
          document.head.appendChild(st);
          return {{ok:true, msg:'PW Focus Mode ENABLED.'}};
        }} else if (!want && st) {{
          st.remove();
          return {{ok:true, msg:'PW Focus Mode DISABLED.'}};
        }}
        return {{ok:true, msg: st ? 'PW Focus Mode is ON.' : 'PW Focus Mode is OFF.'}};
        """
    elif action == "dark_mode":
        force = "null" if enabled is None else ("true" if enabled else "false")
        body = f"""
        const html = document.documentElement;
        const isDark = html.dataset.pwDark === '1';
        const want = {force} === null ? !isDark : {force};
        html.dataset.pwDark = want ? '1' : '0';
        html.style.filter = want ? 'invert(1) hue-rotate(180deg)' : '';
        for (const el of document.querySelectorAll('video, img, iframe')) {{
          el.style.filter = want ? 'invert(1) hue-rotate(180deg)' : '';
        }}
        return {{ok:true, msg: want ? 'PW Dark Mode ENABLED.' : 'PW Dark Mode DISABLED.'}};
        """
    elif action == "enable_right_click":
        body = """
        document.oncontextmenu = null; document.body.oncontextmenu = null;
        document.onselectstart = null; document.body.onselectstart = null;
        document.oncopy = null; document.body.oncopy = null;
        document.addEventListener('contextmenu', e => e.stopPropagation(), true);
        return {ok:true, msg:'Right-click & text copy unlocked on PW.'};
        """
    elif action == "hide_timestamps":
        force = "null" if enabled is None else ("true" if enabled else "false")
        body = f"""
        const els = ['#current-time-placeholder', '#total-time-placeholder', '#progress-placeholder', '.vjs-progress-holder']
          .map(s => document.querySelector(s)).filter(Boolean);
        const hidden = els.length && els[0].style.opacity === '0';
        const want = {force} === null ? !hidden : {force};
        for (const el of els) {{
          el.style.opacity = want ? '0' : '1';
          el.style.pointerEvents = want ? 'none' : 'auto';
        }}
        return {{ok:true, msg: want ? 'PW timestamps & progress bar hidden.' : 'PW timestamps restored.'}};
        """
    elif action == "auto_pause":
        force = "null" if enabled is None else ("true" if enabled else "false")
        body = f"""
        const want = {force} === null ? !window.__pwcAutoPauseOn : {force};
        window.__pwcAutoPauseOn = want;
        if (!window.__pwcAutoPauseBound) {{
          window.__pwcAutoPauseBound = true;
          let pausedByUs = false;
          document.addEventListener('visibilitychange', () => {{
            if (!window.__pwcAutoPauseOn) return;
            const vid = _pwFindVideo();
            if (!vid) return;
            if (document.hidden && !vid.paused) {{ vid.pause(); pausedByUs = true; }}
            else if (!document.hidden && vid.paused && pausedByUs) {{ vid.play().catch(() => {{}}); pausedByUs = false; }}
          }});
        }}
        return {{ok:true, msg: want ? 'PW Auto-Pause on tab switch ENABLED.' : 'PW Auto-Pause DISABLED.'}};
        """
    elif action == "native_pdf":
        body = """
        const u = new URL(window.location.href);
        const raw = u.searchParams.get('pdf');
        if (!raw) return {ok:false, msg:'Current PW tab is not a notes PDF viewer (?pdf= not found).'};
        let target = raw.trim();
        if (/^[A-Za-z0-9+/=]+$/.test(target)) {
          try { const d = atob(target).trim(); if (d.startsWith('https://')) target = d; } catch {}
        }
        try { const dec = decodeURIComponent(target); if (dec.startsWith('https://')) target = dec; } catch {}
        if (!target.startsWith('https://')) return {ok:false, msg:'Could not decode direct HTTPS PDF URL.'};
        window.location.href = target;
        return {ok:true, msg:'Opened PW Notes in native browser PDF viewer.'};
        """
    elif action == "download_class_notes":
        body = """
        const u = new URL(window.location.href);
        const pid = u.searchParams.get('parentId') || u.searchParams.get('batchSlug');
        const sub = u.searchParams.get('batchSubjectId') || u.searchParams.get('subjectSlug');
        const sid = u.searchParams.get('scheduleId');
        const tok = _pwGetToken();
        if (!tok || !pid || !sub || !sid) return {ok:false, msg:'Open a PW lecture page first (missing URL params or token).'};
        const r = await fetch(`https://api.penpencil.co/v1/batches/${pid}/subject/${sub}/schedule/${sid}/schedule-details`, {
          headers: { authorization: `Bearer ${tok}` }
        });
        if (!r.ok) return {ok:false, msg:`PW API error ${r.status}`};
        const j = await r.json();
        const att = j?.data?.homeworkIds?.[0]?.attachmentIds?.[0];
        if (!att) return {ok:false, msg:'No class notes PDF attached to this lecture.'};
        const pdfUrl = (att.baseUrl || '') + (att.key || '');
        return {ok:true, pdf_url: pdfUrl, name: att.name || 'PW_Class_Notes.pdf', msg:'Found class notes PDF: ' + (att.name || 'Notes')};
        """
    elif action == "get_timelines":
        body = """
        const u = new URL(window.location.href);
        const cid = u.searchParams.get('childId');
        const tok = _pwGetToken();
        if (!tok || !cid) return {ok:false, msg:'Open a PW lecture page with childId to fetch topic timestamps.'};
        const r = await fetch(`https://api.penpencil.co/ott/v1/ott/video/details/${cid}`, {
          headers: { authorization: `Bearer ${tok}` }
        });
        if (!r.ok) return {ok:false, msg:`PW timeline API error ${r.status}`};
        const j = await r.json();
        const tls = j?.data?.timelines || [];
        if (!tls.length) return {ok:true, msg:'No topic timestamps available for this lecture.'};
        const lines = [];
        for (const t of tls.slice(0, 10)) {
          for (const st of (t.subtopics || []).slice(0, 6)) {
            lines.push(`${st.startTime} - ${st.name}`);
          }
        }
        return {ok:true, msg:'Lecture Timestamps:\\n' + lines.slice(0, 15).join('\\n')};
        """
    elif action == "jump_to_topic":
        body = f"""
        const q = {topic_q};
        if (!q) return {{ok:false, msg:'Topic keyword batao (e.g. "gauss law" ya "dipole").'}};
        const u = new URL(window.location.href);
        const cid = u.searchParams.get('childId');
        const tok = _pwGetToken();
        if (!tok || !cid) return {{ok:false, msg:'Open a PW lecture page with childId to jump by topic.'}};
        const r = await fetch(`https://api.penpencil.co/ott/v1/ott/video/details/${{cid}}`, {{
          headers: {{ authorization: `Bearer ${{tok}}` }}
        }});
        if (!r.ok) return {{ok:false, msg:`PW timeline API error ${{r.status}}`}};
        const j = await r.json();
        for (const t of (j?.data?.timelines || [])) {{
          for (const st of (t.subtopics || [])) {{
            if (String(st.name || '').toLowerCase().includes(q)) {{
              const s = _pwTimeToSec(st.startTime);
              v.currentTime = s;
              return {{ok:true, msg:`Jumped to topic "${{st.name}}" at ${{st.startTime}}.`}};
            }}
          }}
        }}
        return {{ok:false, msg:`Topic "${{q}}" is lecture ke timestamps mein nahi mila.`}};
        """
    elif action == "copy_current_slide":
        body = """
        const u = new URL(window.location.href);
        let bslug = u.searchParams.get('batchSlug');
        if (bslug && !/^\\d+$/.test(bslug) && u.searchParams.get('parentId')) bslug = u.searchParams.get('parentId');
        const sslug = u.searchParams.get('subjectSlug') || u.searchParams.get('batchSubjectId');
        const sid = u.searchParams.get('scheduleId');
        const tok = _pwGetToken();
        if (!tok || !bslug || !sslug || !sid) return {ok:false, msg:'Open a PW lecture page to fetch current slide.'};
        const r = await fetch(`https://api.penpencil.co/v1/batches/${bslug}/subject/${sslug}/schedule/${sid}/slides`, {
          headers: { authorization: `Bearer ${tok}` }
        });
        if (!r.ok) return {ok:false, msg:`PW slides API error ${r.status}`};
        const j = await r.json();
        const slides = j?.data?.slides || [];
        if (!slides.length) return {ok:false, msg:'No slides available for this lecture.'};
        const cur = Math.floor(v.currentTime || 0);
        let lo = 0, hi = slides.length - 1, idx = 0;
        while (lo <= hi) {
          const mid = (lo + hi) >> 1;
          if (parseInt(slides[mid].timeStamp || '0', 10) <= cur) { idx = mid; lo = mid + 1; } else { hi = mid - 1; }
        }
        const img = slides[idx]?.imgUrl || slides[idx]?.image || slides[idx]?.url || '';
        return {ok: !!img, slide_url: img, msg: img ? `Matched slide #${idx+1} at ${_pwFmtTime(cur)}.` : 'Slide image URL missing.'};
        """
    elif action == "open_recent_lecture":
        body = """
        const tok = _pwGetToken();
        if (!tok) return {ok:false, msg:'PW token not found in browser localStorage.'};
        const d = new Date(); d.setDate(d.getDate() - 7);
        const r = await fetch(`https://api.penpencil.co/v3/video-stats/recent-watch?modifiedAt=${d.toISOString().replace('Z','')}`, {
          headers: { authorization: `Bearer ${tok}` }
        });
        if (!r.ok) return {ok:false, msg:`Recent watch API error ${r.status}`};
        const j = await r.json();
        const lec = j?.data?.[0];
        if (!lec) return {ok:false, msg:'No recent watched lecture found.'};
        const w = new URL('https://www.pw.live/watch/');
        if (lec.batchDetail?.slug) w.searchParams.set('batchSlug', lec.batchDetail.slug);
        if (lec.batchSubjectId) { w.searchParams.set('batchSubjectId', lec.batchSubjectId); w.searchParams.set('subjectSlug', lec.batchSubjectId); }
        if (lec.typeId) w.searchParams.set('scheduleId', lec.typeId);
        window.location.href = w.href;
        return {ok:true, msg:'Opening most recent PW lecture...'};
        """
    elif action in ("toggle_notes", "toggle_timeline", "toggle_doubt", "toggle_chat"):
        kw_map = {
            "toggle_notes": ("notes", "note"),
            "toggle_timeline": ("timeline", "timestamp"),
            "toggle_doubt": ("doubt", "ask"),
            "toggle_chat": ("chat", "comment"),
        }
        k1, k2 = kw_map[action]
        body = f"""
        const btns = Array.from(document.querySelectorAll('button, [role="button"]'));
        const hit = btns.find(b => {{
          const t = ((b.getAttribute('aria-label') || '') + ' ' + (b.innerText || '') + ' ' + (b.title || '')).toLowerCase();
          return t.includes({json.dumps(k1)}) || t.includes({json.dumps(k2)});
        }});
        if (hit) {{ hit.click(); return {{ok:true, msg:'Toggled PW {k1} panel.'}}; }}
        return {{ok:false, msg:'Could not find {k1} button on current PW page.'}};
        """
    elif action == "status":
        body = """
        const rem = Math.max(0, (v.duration || 0) - (v.currentTime || 0));
        const effRem = rem / Math.max(0.25, v.playbackRate || 1.0);
        const fin = new Date(Date.now() + effRem * 1000);
        const finStr = fin.toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
        return {
          ok: true,
          msg: `PW Lecture: ${_pwFmtTime(v.currentTime)} / ${_pwFmtTime(v.duration)} | Speed: ${v.playbackRate}x | Left: ${_pwFmtTime(effRem)} (Finishes ~${finStr}) | ${v.paused ? 'PAUSED' : 'PLAYING'}`
        };
        """
    elif action == "screenshot":
        body = """
        const c = document.createElement('canvas');
        c.width = v.videoWidth || 1280; c.height = v.videoHeight || 720;
        const ctx = c.getContext('2d');
        ctx.drawImage(v, 0, 0, c.width, c.height);
        return {ok:true, b64: c.toDataURL('image/png').split(',')[1], msg:'Captured PW board frame.'};
        """
    elif action == "quick_exit":
        body = "if(document.fullscreenElement) await document.exitFullscreen(); window.history.back(); return {ok:true, msg:'Exited PW lecture player.'};"
    else:
        body = "return {ok:false, msg:'Unsupported browser action.'};"

    no_video = {
        "skip_promo", "close_poll", "focus_mode", "dark_mode", "enable_right_click",
        "hide_timestamps", "toggle_notes", "toggle_timeline", "toggle_doubt",
        "toggle_chat", "quick_exit", "native_pdf", "auto_pause",
        "download_class_notes", "get_timelines", "open_recent_lecture",
    }
    guard = (
        "const v = _pwFindVideo();"
        if action in no_video
        else "const v = _pwFindVideo(); if (!v) return {ok:false, msg:'No active PW lecture video found on this tab.'};"
    )
    return f"(async () => {{ {PW_JS_PRELUDE} {guard} {body} }})()"
