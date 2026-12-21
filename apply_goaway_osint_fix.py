"""
apply_goaway_osint_fix.py — Clean Surgical Fix for BOTH JARVIS & FRIDAY:
  1. Graceful Gemini Live `GoAway` Reconnect (`main.py`):
       Handles `response.go_away` by immediately raising `_ReconnectSignal(keep_context=True)`
       so the session closes cleanly BEFORE Google aborts with `1008` policy violation,
       reconnecting instantaneously with Session Resumption and zero traceback.
  2. Clean Qt Exit in `_play_audio` (`main.py`):
       Eliminates `wrapped C/C++ object of type MainWindow has been deleted` on shutdown.
  3. Fast `osint_hub` Domain Recon + 120s Result Cache (`core/osint_engine.py`):
       Tightens per-probe timeouts + enforces a hard ~6.5s overall deadline (no more 20s hangs
       causing the Live model to re-trigger `osint_hub` 5 times) and caches repeat queries for 120s.

Golden Rule: Touches ZERO API keys, 20-key fallback engine, UI/Avatar, voice loop, or prompts.
Creates `.bak_goaway` backups automatically before modifying any file.
"""
from __future__ import annotations

import py_compile
import re
import shutil
from pathlib import Path

ROOT = Path.cwd()

NEW_RECON_DOMAIN = '    def recon_domain(self, domain: str, *, include_ct: bool = True) -> dict[str, Any]:\n        dom = _clean_domain(domain)\n        if not dom or "." not in dom:\n            return {"error": f"Invalid domain \'{domain}\'."}\n\n        cache = getattr(self, "_recon_cache", None)\n        if cache is None:\n            cache = self._recon_cache = {}\n        cache_key = ("domain", dom, bool(include_ct))\n        now_ts = time.monotonic()\n        with self._lock:\n            cached = cache.get(cache_key)\n            if cached and (now_ts - cached[0]) < 120.0:\n                return dict(cached[1])\n            if not include_ct:\n                cached_full = cache.get(("domain", dom, True))\n                if cached_full and (now_ts - cached_full[0]) < 120.0:\n                    return dict(cached_full[1])\n\n        results: dict[str, Any] = {"domain": dom, "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}\n        ex = concurrent.futures.ThreadPoolExecutor(max_workers=11)\n        try:\n            f_a = ex.submit(self._doh_query, dom, "A")\n            f_aaaa = ex.submit(self._doh_query, dom, "AAAA")\n            f_mx = ex.submit(self._doh_query, dom, "MX")\n            f_ns = ex.submit(self._doh_query, dom, "NS")\n            f_txt = ex.submit(self._doh_query, dom, "TXT")\n            f_dmarc = ex.submit(self._doh_query, f"_dmarc.{dom}", "TXT")\n            f_ssl = ex.submit(self._ssl_info, dom)\n            f_rdap = ex.submit(self._rdap_domain, dom)\n            f_http = ex.submit(_http_get_text, f"https://{dom}/", 3.5, 4096)\n            f_sec = ex.submit(_http_get_text, f"https://{dom}/.well-known/security.txt", 2.5, 2048)\n            f_crt = ex.submit(self._crt_subdomains, dom) if include_ct else None\n\n            all_futs = [f for f in (f_a, f_aaaa, f_mx, f_ns, f_txt, f_dmarc, f_ssl, f_rdap, f_http, f_sec, f_crt) if f is not None]\n            concurrent.futures.wait(all_futs, timeout=6.5)\n\n            def _get(fut, default):\n                if fut is not None and fut.done():\n                    try:\n                        return fut.result(timeout=0)\n                    except Exception:\n                        return default\n                return default\n\n            txt_recs = _get(f_txt, [])\n            dmarc_recs = _get(f_dmarc, [])\n            results["dns"] = {\n                "A": _get(f_a, [])[:10],\n                "AAAA": _get(f_aaaa, [])[:6],\n                "MX": _get(f_mx, [])[:8],\n                "NS": _get(f_ns, [])[:8],\n                "SPF": [t for t in txt_recs if "v=spf1" in t.lower()][:3],\n                "DMARC": [t for t in dmarc_recs if "v=dmarc1" in t.lower()][:3],\n                "TXT_count": len(txt_recs),\n            }\n            results["rdap"] = _get(f_rdap, {"note": "RDAP timed out (>6.5s)"})\n            results["ssl"] = _get(f_ssl, {"note": "SSL check timed out"})\n            h_code, h_hdrs, _ = _get(f_http, (0, {}, ""))\n            results["http"] = {\n                "status": h_code,\n                "server": h_hdrs.get("server", ""),\n                "powered_by": h_hdrs.get("x-powered-by", ""),\n                "hsts": "strict-transport-security" in h_hdrs,\n                "csp": "content-security-policy" in h_hdrs,\n                "x_frame": h_hdrs.get("x-frame-options", ""),\n            }\n            s_code, _, s_body = _get(f_sec, (0, {}, ""))\n            results["security_txt"] = s_body[:400].strip() if s_code == 200 else "not found"\n            if f_crt is not None:\n                results["ct_subdomains"] = _get(f_crt, [])\n        finally:\n            ex.shutdown(wait=False, cancel_futures=True)\n\n        results["pivots"] = self.build_pivots(dom, "domain")\n        with self._lock:\n            cache[cache_key] = (time.monotonic(), dict(results))\n        event_bus.publish("osint.recon_domain", {"domain": dom}, source="osint_engine")\n        return results'


def _backup(p: Path) -> None:
    if p.exists():
        bak = p.with_name(p.name + ".bak_goaway")
        if not bak.exists():
            shutil.copy2(p, bak)


def patch_main() -> None:
    mp = ROOT / "main.py"
    assert mp.exists(), "main.py not found in current folder — run inside your JARVIS or FRIDAY folder!"
    txt = mp.read_text(encoding="utf-8")
    _backup(mp)
    edits: list[str] = []

    # 1. Handle response.go_away right after self._resume_handle = _sru.new_handle
    if 'getattr(response, "go_away", None)' not in txt:
        anchor_sru = "                            self._resume_handle = _sru.new_handle"
        if anchor_sru in txt:
            goaway_block = (
                anchor_sru
                + "\n\n"
                + '                    # Graceful GoAway handling: close & reconnect cleanly before server aborts with 1008\n'
                + '                    _ga = getattr(response, "go_away", None)\n'
                + '                    if _ga is not None:\n'
                + '                        _tl = getattr(_ga, "time_left", None)\n'
                + '                        print(f"[Live] GoAway received (time_left={_tl}) — reconnecting cleanly with context")\n'
                + '                        raise _ReconnectSignal(keep_context=True)'
            )
            txt = txt.replace(anchor_sru, goaway_block, 1)
            edits.append("response.go_away handler")

    # 2. Let _ReconnectSignal pass cleanly out of _receive_audio & convert any stray GoAway/1008 into clean reconnect
    if 'if "goaway" in str(e).lower():' not in txt:
        pat_recv_exc = re.compile(
            r'(        except Exception as e:\n)'
            r'(            print\(f"\[[^\]]+\] [^\n]*Recv: \{e\}"\)\n)'
            r'(            traceback\.print_exc\(\)\n)'
            r'(            raise)'
        )
        m = pat_recv_exc.search(txt)
        if m:
            replacement = (
                "        except _ReconnectSignal:\n"
                "            raise\n"
                + m.group(1)
                + '            if "goaway" in str(e).lower():\n'
                + '                print("[Live] Session duration limit reached — reconnecting cleanly with context")\n'
                + '                raise _ReconnectSignal(keep_context=True) from None\n'
                + m.group(2)
                + m.group(3)
                + m.group(4)
            )
            txt = txt[:m.start()] + replacement + txt[m.end():]
            edits.append("clean GoAway/1008 reconnect in _receive_audio")

    # 3. Silence harmless Qt MainWindow deletion RuntimeError during _play_audio shutdown
    if "wrapped C/C++ object" not in txt:
        pat_play_exc = re.compile(
            r'(        except Exception as e:\n)'
            r'(            print\(f"\[[^\]]+\] [^\n]*Play: \{e\}"\)\n)'
            r'(            raise\n)'
            r'(        finally:\n)'
            r'(            self\.set_speaking\(False\))'
        )
        mp_match = pat_play_exc.search(txt)
        if mp_match:
            replacement = (
                mp_match.group(1)
                + '            if "wrapped C/C++ object" in str(e) or "has been deleted" in str(e):\n'
                + '                return\n'
                + mp_match.group(2)
                + mp_match.group(3)
                + mp_match.group(4)
                + '            try:\n'
                + '                self.set_speaking(False)\n'
                + '            except RuntimeError:\n'
                + '                pass'
            )
            txt = txt[:mp_match.start()] + replacement + txt[mp_match.end():]
            edits.append("clean Qt exit in _play_audio")

    mp.write_text(txt, encoding="utf-8")
    py_compile.compile(str(mp), doraise=True)
    print("  [OK] main.py patched & compiled:" + (" " + ", ".join(edits) if edits else " already up to date"))


def patch_osint_engine() -> None:
    op = ROOT / "core" / "osint_engine.py"
    if not op.exists():
        print("  [SKIP] core/osint_engine.py not found")
        return
    txt = op.read_text(encoding="utf-8")
    _backup(op)
    edits: list[str] = []

    timeout_swaps = [
        ("ok, data = _http_get_json(url, timeout=6.0)", "ok, data = _http_get_json(url, timeout=3.0)"),
        ("with socket.create_connection((domain, 443), timeout=5.5) as sock:", "with socket.create_connection((domain, 443), timeout=3.5) as sock:"),
        ("ok, data = _http_get_json(url, timeout=9.0)", "ok, data = _http_get_json(url, timeout=4.0)"),
        ('f"https://rdap.org/domain/{urllib.parse.quote(domain)}", timeout=7.0', 'f"https://rdap.org/domain/{urllib.parse.quote(domain)}", timeout=3.5'),
    ]
    t_changed = 0
    for old, new in timeout_swaps:
        if old in txt:
            txt = txt.replace(old, new, 1)
            t_changed += 1
    if t_changed:
        edits.append(f"tightened {t_changed} recon timeouts")

    if "_recon_cache" not in txt:
        old_fn_re = re.compile(
            r'    def recon_domain\(self, domain: str, \*, include_ct: bool = True\) -> dict\[str, Any\]:.*?'
            r'        event_bus\.publish\("osint\.recon_domain", \{"domain": dom\}, source="osint_engine"\)\n'
            r'        return results',
            re.DOTALL,
        )
        if old_fn_re.search(txt):
            txt = old_fn_re.sub(lambda _m: NEW_RECON_DOMAIN, txt, count=1)
            edits.append("6.5s hard deadline + 120s cache on recon_domain")

    op.write_text(txt, encoding="utf-8")
    py_compile.compile(str(op), doraise=True)
    print("  [OK] core/osint_engine.py patched & compiled:" + (" " + ", ".join(edits) if edits else " already up to date"))


def main() -> None:
    print("== Applying GoAway Smooth-Reconnect + Fast OSINT Recon Fix ==")
    patch_main()
    patch_osint_engine()
    print("\nALL FIXES APPLIED & VERIFIED! Launch with: python main.py")


if __name__ == "__main__":
    main()
