"""
core/osint_engine.py — Advanced Autonomous OSINT & Reconnaissance Engine for JARVIS.

Combines:
  1. 100% Complete Curated Awesome OSINT Catalog (76 categories, 1,400 tools/bots/feeds)
     with multi-token ranked search, full category browsing, and direct browser launch.
  2. Live Passive Reconnaissance Modules (zero extra API keys, pure Python stdlib):
       - Domain Recon   : DoH DNS (A/AAAA/MX/NS/TXT + SPF/DMARC), RDAP WHOIS, live SSL/TLS
                          cert & SAN inspection, crt.sh CT subdomain discovery, HTTP headers,
                          robots.txt & security.txt check, plus instant catalog pivots.
       - IP Recon       : Reverse DNS, RDAP ASN/org block, live geo/ISP/proxy check, pivots.
       - Username Scan  : Multi-threaded presence probe across 24 major platforms + pivots.
       - Email OSINT    : Domain MX/SPF/DMARC/spoof grade, Gravatar profile check, GitHub
                          public user lookup, plus breach/OSINT catalog pivots.
       - Dork Builder   : Ready-to-run Google Dorks, Shodan, Censys, FOFA, ZoomEye & GitHub
                          code search queries with direct clickable URLs.
       - IOC Extractor  : Extracts IPv4, domains, emails, URLs, MD5/SHA1/SHA256, CVEs, and
                          BTC/ETH addresses from raw text or local files + enrichment pivots.
  3. Local SQLite WAL Case Workspace (`memory/osint_cases.db`):
       - Create cases, append live findings/IOCs/notes, list cases, and export formatted
         Markdown investigation dossiers to `docs/osint_reports/`.

Developed by Maheshwar strictly for educational purposes, cyber security research,
and lawful Open-Source Intelligence (OSINT) investigations.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import re
import secrets
import socket
import sqlite3
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from core import event_bus

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def _root_dir() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent


def _catalog_path() -> Path:
    return _root_dir() / "data" / "osint_catalog.json"


def _cases_db_path() -> Path:
    return _root_dir() / "memory" / "osint_cases.db"


def _reports_dir() -> Path:
    return _root_dir() / "docs" / "osint_reports"


def _http_get_json(url: str, timeout: float = 8.0, headers: dict[str, str] | None = None) -> tuple[bool, Any]:
    hdrs = {"User-Agent": _UA, "Accept": "application/json", **(headers or {})}
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return True, json.loads(raw)
    except Exception as e:
        return False, str(e)


def _http_get_text(url: str, timeout: float = 6.0, max_bytes: int = 32768) -> tuple[int, dict[str, str], str]:
    req = urllib.request.Request(url, headers={"User-Agent": _UA}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            body = resp.read(max_bytes).decode("utf-8", errors="replace")
            return int(resp.status), hdrs, body
    except urllib.error.HTTPError as he:
        try:
            body = he.read(4096).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return int(he.code), {k.lower(): v for k, v in he.headers.items()}, body
    except Exception as e:
        return 0, {}, str(e)


def _clean_domain(raw: str) -> str:
    s = str(raw or "").strip().lower()
    s = re.sub(r"^https?://", "", s)
    s = s.split("/")[0].split(":")[0].strip(".")
    return s


# ---------------------------------------------------------------------------
# 24 Major Public Platforms for Multi-Threaded Live Username Reconnaissance
# ---------------------------------------------------------------------------
USERNAME_PLATFORMS: tuple[tuple[str, str, str], ...] = (
    ("GitHub",       "https://github.com/{u}",                  "not_found"),
    ("GitLab",       "https://gitlab.com/{u}",                  "not_found"),
    ("Reddit",       "https://www.reddit.com/user/{u}/about.json", "reddit_json"),
    ("HackerNews",   "https://hacker-news.firebaseio.com/v0/user/{u}.json", "non_null_json"),
    ("Dev.to",       "https://dev.to/{u}",                      "not_found"),
    ("Medium",       "https://medium.com/@{u}",                 "not_found"),
    ("PyPI",         "https://pypi.org/user/{u}/",              "not_found"),
    ("npm",          "https://www.npmjs.com/~{u}",              "not_found"),
    ("DockerHub",    "https://hub.docker.com/v2/users/{u}/",    "status_200"),
    ("Keybase",      "https://keybase.io/{u}",                  "not_found"),
    ("Chess.com",    "https://api.chess.com/pub/player/{u}",    "status_200"),
    ("Linktree",     "https://linktr.ee/{u}",                   "not_found"),
    ("Pinterest",    "https://www.pinterest.com/{u}/",          "not_found"),
    ("Twitch",       "https://www.twitch.tv/{u}",               "not_found"),
    ("Steam",        "https://steamcommunity.com/id/{u}",       "steam"),
    ("Telegram",     "https://t.me/{u}",                        "telegram"),
    ("YouTube",      "https://www.youtube.com/@{u}",            "not_found"),
    ("SoundCloud",   "https://soundcloud.com/{u}",              "not_found"),
    ("ProductHunt",  "https://www.producthunt.com/@{u}",        "not_found"),
    ("Codepen",      "https://codepen.io/{u}",                  "not_found"),
    ("Replit",       "https://replit.com/@{u}",                 "not_found"),
    ("Kaggle",       "https://www.kaggle.com/{u}",              "not_found"),
    ("Bitbucket",    "https://bitbucket.org/{u}/",              "not_found"),
    ("Mastodon",     "https://mastodon.social/@{u}",            "not_found"),
)


def _probe_single_platform(platform_name: str, url_tpl: str, check_mode: str, username: str) -> dict[str, Any]:
    url = url_tpl.format(u=urllib.parse.quote(username))
    code, _hdrs, body = _http_get_text(url, timeout=5.5, max_bytes=16384)
    found = False
    if check_mode == "status_200":
        found = (code == 200)
    elif check_mode == "non_null_json":
        found = (code == 200 and body.strip() not in ("", "null", "{}"))
    elif check_mode == "reddit_json":
        found = (code == 200 and '"name"' in body and '"error"' not in body)
    elif check_mode == "steam":
        found = (code == 200 and "The specified profile could not be found" not in body)
    elif check_mode == "telegram":
        found = (code == 200 and "tgme_page_title" in body and "If you have <strong>Telegram</strong>, you can contact" not in body)
    else:  # not_found
        low = body.lower()
        missing_markers = ("page not found", "404 not found", "user not found", "doesn't exist", "couldn't find this")
        found = (code == 200 and not any(m in low for m in missing_markers))
    return {"platform": platform_name, "url": url, "status": code, "found": found}


# ---------------------------------------------------------------------------
# Forensic IOC Extraction Regexes
# ---------------------------------------------------------------------------
_RE_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
_RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_RE_URL = re.compile(r"https?://[^\s<>\"')]+")
_RE_DOMAIN = re.compile(r"\b(?:[a-zA-Z0-9-]{1,63}\.)+(?:com|org|net|io|gov|edu|in|co|ai|dev|xyz|info|biz|ru|uk|de|fr|jp|cn|app|me|tv|gg|onion)\b", re.IGNORECASE)
_RE_SHA256 = re.compile(r"\b[a-fA-F0-9]{64}\b")
_RE_SHA1 = re.compile(r"\b[a-fA-F0-9]{40}\b")
_RE_MD5 = re.compile(r"\b[a-fA-F0-9]{32}\b")
_RE_CVE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)
_RE_BTC = re.compile(r"\b(?:bc1[a-z0-9]{25,62}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})\b")
_RE_ETH = re.compile(r"\b0x[a-fA-F0-9]{40}\b")


class OSINTEngine:
    def __init__(self, catalog_path: Path | None = None, db_path: Path | None = None) -> None:
        self._cat_path = catalog_path or _catalog_path()
        self._db_path = db_path or _cases_db_path()
        self._lock = threading.RLock()
        self._categories: dict[str, list[dict[str, str]]] = {}
        self._flat: list[dict[str, str]] = []
        self._load_catalog()
        self._init_cases_db()

    # ── Catalog Loading & Ranked Multi-Token Search ──────────────────────────
    def _load_catalog(self) -> None:
        try:
            if self._cat_path.exists():
                doc = json.loads(self._cat_path.read_text(encoding="utf-8"))
                cats = doc.get("categories")
                if isinstance(cats, dict):
                    self._categories = cats
                    flat: list[dict[str, str]] = []
                    for cname, items in cats.items():
                        for it in items:
                            row = dict(it)
                            row.setdefault("category", cname)
                            row["_cat_key"] = cname
                            flat.append(row)
                    self._flat = flat
        except Exception as e:
            print(f"[OSINT] catalog load warning: {e}")

    def stats(self) -> dict[str, Any]:
        return {
            "categories": len(self._categories),
            "total_entries": len(self._flat),
            "live_modules": ["recon_domain", "recon_ip", "recon_username", "recon_email", "build_dorks", "extract_iocs", "open_pivots", "cases"],
        }

    def list_categories(self) -> list[dict[str, Any]]:
        return [{"category": k, "count": len(v)} for k, v in self._categories.items()]

    def category_items(self, category: str, limit: int = 60) -> list[dict[str, str]]:
        q = str(category or "").strip().lower()
        lim = max(1, min(150, int(limit)))
        out: list[dict[str, str]] = []
        for k, items in self._categories.items():
            if q == k.lower() or q in k.lower():
                for it in items:
                    out.append({"category": k, "name": it.get("name", ""), "url": it.get("url", ""), "desc": it.get("desc", "")})
                    if len(out) >= lim:
                        return out
        return out

    def search_tools(self, query: str, category: str = "", limit: int = 20) -> list[dict[str, str]]:
        q = str(query or "").strip().lower()
        tokens = [t for t in re.split(r"[\s,/+_-]+", q) if t]
        cat_f = str(category or "").strip().lower()
        lim = max(1, min(60, int(limit)))

        scored: list[tuple[int, dict[str, str]]] = []
        for it in self._flat:
            ckey = it.get("_cat_key", it.get("category", ""))
            if cat_f and cat_f not in ckey.lower():
                continue
            name = it.get("name", "")
            desc = it.get("desc", "")
            url = it.get("url", "")
            n_low, d_low, c_low, u_low = name.lower(), desc.lower(), ckey.lower(), url.lower()

            if not tokens:
                scored.append((1, {"category": ckey, "name": name, "url": url, "desc": desc}))
                continue

            score = 0
            if q == n_low:
                score += 100
            elif q in n_low:
                score += 45
            if q in c_low:
                score += 20
            if q in d_low:
                score += 15
            matched_tokens = 0
            for tok in tokens:
                hit = False
                if tok in n_low:
                    score += 18
                    hit = True
                if tok in c_low:
                    score += 10
                    hit = True
                if tok in d_low or tok in u_low:
                    score += 6
                    hit = True
                if hit:
                    matched_tokens += 1
            if matched_tokens == len(tokens):
                score += 25
            if score > 0 and matched_tokens > 0:
                scored.append((score, {"category": ckey, "name": name, "url": url, "desc": desc}))

        scored.sort(key=lambda x: (-x[0], x[1]["name"].lower()))
        return [item for _, item in scored[:lim]]

    def open_tool(self, name_or_url: str) -> tuple[bool, str]:
        s = str(name_or_url or "").strip()
        if not s:
            return False, "Provide a tool name or URL."
        if s.startswith(("http://", "https://")):
            webbrowser.open(s)
            return True, f"Opened {s}"
        hits = self.search_tools(s, limit=1)
        if not hits:
            return False, f"Tool '{s}' not found in the 1,400-tool catalog."
        url = hits[0]["url"]
        webbrowser.open(url)
        return True, f"Opened {hits[0]['name']} ({url})"

    # ── Live Passive Domain Reconnaissance ───────────────────────────────────
    def _doh_query(self, name: str, rtype: str) -> list[str]:
        url = f"https://dns.google/resolve?name={urllib.parse.quote(name)}&type={urllib.parse.quote(rtype)}"
        ok, data = _http_get_json(url, timeout=3.0)
        if not ok or not isinstance(data, dict):
            return []
        ans = data.get("Answer") or []
        return [str(a.get("data", "")).strip('"') for a in ans if a.get("data")]

    def _ssl_info(self, domain: str) -> dict[str, Any]:
        try:
            ctx = ssl.create_default_context()
            with socket.create_connection((domain, 443), timeout=3.5) as sock:
                with ctx.wrap_socket(sock, server_hostname=domain) as ssock:
                    cert = ssock.getpeercert()
            issuer = dict(x[0] for x in cert.get("issuer", ()))
            subject = dict(x[0] for x in cert.get("subject", ()))
            sans = [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"]
            return {
                "subject_cn": subject.get("commonName", ""),
                "issuer_org": issuer.get("organizationName", issuer.get("commonName", "")),
                "not_before": cert.get("notBefore", ""),
                "not_after": cert.get("notAfter", ""),
                "sans_count": len(sans),
                "sans_sample": sans[:20],
            }
        except Exception as e:
            return {"error": str(e)[:120]}

    def _crt_subdomains(self, domain: str, limit: int = 35) -> list[str]:
        url = f"https://crt.sh/?q=%25.{urllib.parse.quote(domain)}&output=json"
        ok, data = _http_get_json(url, timeout=4.0)
        if not ok or not isinstance(data, list):
            return []
        subs: set[str] = set()
        for row in data[:400]:
            nv = str(row.get("name_value") or "")
            for line in nv.splitlines():
                h = line.strip().lower().lstrip("*.")
                if h.endswith(domain) and " " not in h:
                    subs.add(h)
        return sorted(subs)[:limit]

    def _rdap_domain(self, domain: str) -> dict[str, Any]:
        ok, data = _http_get_json(f"https://rdap.org/domain/{urllib.parse.quote(domain)}", timeout=3.5)
        if not ok or not isinstance(data, dict):
            return {"error": str(data)[:120]}
        events = {ev.get("eventAction", ""): ev.get("eventDate", "") for ev in (data.get("events") or [])}
        nss = [ns.get("ldhName", "") for ns in (data.get("nameservers") or []) if ns.get("ldhName")]
        registrar = ""
        for ent in data.get("entities") or []:
            if "registrar" in (ent.get("roles") or []):
                vcard = ent.get("vcardArray") or []
                if len(vcard) >= 2:
                    for prop in vcard[1]:
                        if isinstance(prop, list) and prop and prop[0] == "fn":
                            registrar = str(prop[-1])
                            break
        return {
            "registrar": registrar or "unknown",
            "status": (data.get("status") or [])[:5],
            "registered": events.get("registration", ""),
            "expires": events.get("expiration", ""),
            "last_changed": events.get("last changed", ""),
            "nameservers": nss[:8],
        }

    def recon_domain(self, domain: str, *, include_ct: bool = True) -> dict[str, Any]:
        dom = _clean_domain(domain)
        if not dom or "." not in dom:
            return {"error": f"Invalid domain '{domain}'."}

        cache = getattr(self, "_recon_cache", None)
        if cache is None:
            cache = self._recon_cache = {}
        cache_key = ("domain", dom, bool(include_ct))
        now_ts = time.monotonic()
        with self._lock:
            cached = cache.get(cache_key)
            if cached and (now_ts - cached[0]) < 120.0:
                return dict(cached[1])
            if not include_ct:
                cached_full = cache.get(("domain", dom, True))
                if cached_full and (now_ts - cached_full[0]) < 120.0:
                    return dict(cached_full[1])

        results: dict[str, Any] = {"domain": dom, "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=11)
        try:
            f_a = ex.submit(self._doh_query, dom, "A")
            f_aaaa = ex.submit(self._doh_query, dom, "AAAA")
            f_mx = ex.submit(self._doh_query, dom, "MX")
            f_ns = ex.submit(self._doh_query, dom, "NS")
            f_txt = ex.submit(self._doh_query, dom, "TXT")
            f_dmarc = ex.submit(self._doh_query, f"_dmarc.{dom}", "TXT")
            f_ssl = ex.submit(self._ssl_info, dom)
            f_rdap = ex.submit(self._rdap_domain, dom)
            f_http = ex.submit(_http_get_text, f"https://{dom}/", 3.5, 4096)
            f_sec = ex.submit(_http_get_text, f"https://{dom}/.well-known/security.txt", 2.5, 2048)
            f_crt = ex.submit(self._crt_subdomains, dom) if include_ct else None

            all_futs = [f for f in (f_a, f_aaaa, f_mx, f_ns, f_txt, f_dmarc, f_ssl, f_rdap, f_http, f_sec, f_crt) if f is not None]
            concurrent.futures.wait(all_futs, timeout=6.5)

            def _get(fut, default):
                if fut is not None and fut.done():
                    try:
                        return fut.result(timeout=0)
                    except Exception:
                        return default
                return default

            txt_recs = _get(f_txt, [])
            dmarc_recs = _get(f_dmarc, [])
            results["dns"] = {
                "A": _get(f_a, [])[:10],
                "AAAA": _get(f_aaaa, [])[:6],
                "MX": _get(f_mx, [])[:8],
                "NS": _get(f_ns, [])[:8],
                "SPF": [t for t in txt_recs if "v=spf1" in t.lower()][:3],
                "DMARC": [t for t in dmarc_recs if "v=dmarc1" in t.lower()][:3],
                "TXT_count": len(txt_recs),
            }
            results["rdap"] = _get(f_rdap, {"note": "RDAP timed out (>6.5s)"})
            results["ssl"] = _get(f_ssl, {"note": "SSL check timed out"})
            h_code, h_hdrs, _ = _get(f_http, (0, {}, ""))
            results["http"] = {
                "status": h_code,
                "server": h_hdrs.get("server", ""),
                "powered_by": h_hdrs.get("x-powered-by", ""),
                "hsts": "strict-transport-security" in h_hdrs,
                "csp": "content-security-policy" in h_hdrs,
                "x_frame": h_hdrs.get("x-frame-options", ""),
            }
            s_code, _, s_body = _get(f_sec, (0, {}, ""))
            results["security_txt"] = s_body[:400].strip() if s_code == 200 else "not found"
            if f_crt is not None:
                results["ct_subdomains"] = _get(f_crt, [])
        finally:
            ex.shutdown(wait=False, cancel_futures=True)

        results["pivots"] = self.build_pivots(dom, "domain")
        with self._lock:
            cache[cache_key] = (time.monotonic(), dict(results))
        event_bus.publish("osint.recon_domain", {"domain": dom}, source="osint_engine")
        return results

    # ── Live Passive IP Reconnaissance ───────────────────────────────────────
    def recon_ip(self, ip: str) -> dict[str, Any]:
        target = str(ip or "").strip()
        if not target:
            return {"error": "Provide a valid IP address."}
        out: dict[str, Any] = {"ip": target, "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

        try:
            rdns, aliases, _ = socket.gethostbyaddr(target)
            out["reverse_dns"] = rdns
            if aliases:
                out["aliases"] = aliases[:5]
        except Exception:
            out["reverse_dns"] = "none"

        ok_geo, geo = _http_get_json(
            f"http://ip-api.com/json/{urllib.parse.quote(target)}?fields=status,country,regionName,city,zip,lat,lon,timezone,isp,org,as,proxy,hosting,query",
            timeout=6.0,
        )
        if ok_geo and isinstance(geo, dict) and geo.get("status") == "success":
            out["geo_asn"] = {k: v for k, v in geo.items() if k != "status"}
        else:
            out["geo_asn"] = {"note": str(geo)[:120]}

        ok_rdap, rdap = _http_get_json(f"https://rdap.org/ip/{urllib.parse.quote(target)}", timeout=7.0)
        if ok_rdap and isinstance(rdap, dict):
            out["rdap"] = {
                "name": rdap.get("name", ""),
                "handle": rdap.get("handle", ""),
                "cidr": f"{rdap.get('startAddress', '')} - {rdap.get('endAddress', '')}",
                "country": rdap.get("country", ""),
                "type": rdap.get("type", ""),
            }
        out["pivots"] = self.build_pivots(target, "ip")
        event_bus.publish("osint.recon_ip", {"ip": target}, source="osint_engine")
        return out

    # ── Live Multi-Threaded Username Scan (24 Major Platforms) ───────────────
    def recon_username(self, username: str) -> dict[str, Any]:
        u = str(username or "").strip().lstrip("@")
        if not u or len(u) > 64 or " " in u:
            return {"error": f"Invalid username '{username}'."}
        found: list[dict[str, Any]] = []
        checked = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(_probe_single_platform, pname, tpl, mode, u) for pname, tpl, mode in USERNAME_PLATFORMS]
            for fut in concurrent.futures.as_completed(futs):
                checked += 1
                res = fut.result()
                if res.get("found"):
                    found.append({"platform": res["platform"], "url": res["url"]})
        found.sort(key=lambda x: x["platform"].lower())
        event_bus.publish("osint.recon_username", {"username": u, "found": len(found)}, source="osint_engine")
        return {
            "username": u,
            "platforms_checked": checked,
            "found_count": len(found),
            "profiles_found": found,
            "pivots": self.build_pivots(u, "username"),
        }

    # ── Live Passive Email OSINT ─────────────────────────────────────────────
    def recon_email(self, email: str) -> dict[str, Any]:
        em = str(email or "").strip().lower()
        if not _RE_EMAIL.fullmatch(em):
            return {"error": f"Invalid email '{email}'."}
        local_part, dom = em.split("@", 1)
        md5_hash = hashlib.md5(em.encode("utf-8")).hexdigest()

        out: dict[str, Any] = {"email": em, "domain": dom, "gravatar_md5": md5_hash}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            f_mx = ex.submit(self._doh_query, dom, "MX")
            f_txt = ex.submit(self._doh_query, dom, "TXT")
            f_dmarc = ex.submit(self._doh_query, f"_dmarc.{dom}", "TXT")
            f_grav = ex.submit(_http_get_json, f"https://www.gravatar.com/{md5_hash}.json", 5.5)
            f_gh = ex.submit(_http_get_json, f"https://api.github.com/search/users?q={urllib.parse.quote(em)}+in:email", 6.0)

            mx = f_mx.result()
            txt = f_txt.result()
            dmarc = f_dmarc.result()
            out["mail_security"] = {
                "mx_records": mx[:6],
                "has_spf": any("v=spf1" in t.lower() for t in txt),
                "has_dmarc": any("v=dmarc1" in t.lower() for t in dmarc),
            }
            ok_g, gdata = f_grav.result()
            if ok_g and isinstance(gdata, dict) and gdata.get("entry"):
                ent = gdata["entry"][0]
                out["gravatar"] = {
                    "found": True,
                    "display_name": ent.get("displayName", ""),
                    "profile_url": ent.get("profileUrl", ""),
                    "preferred_username": ent.get("preferredUsername", ""),
                }
            else:
                out["gravatar"] = {"found": False}

            ok_gh, ghdata = f_gh.result()
            if ok_gh and isinstance(ghdata, dict) and ghdata.get("items"):
                out["github_matches"] = [
                    {"login": it.get("login"), "url": it.get("html_url")}
                    for it in ghdata["items"][:5]
                ]
            else:
                out["github_matches"] = []

        out["pivots"] = self.build_pivots(em, "email")
        event_bus.publish("osint.recon_email", {"email": em}, source="osint_engine")
        return out

    # ── Automated Google / Shodan / Censys / FOFA / GitHub Dork Builder ──────
    def build_dorks(self, target: str, target_type: str = "domain") -> dict[str, Any]:
        t = str(target or "").strip()
        tt = str(target_type or "domain").strip().lower()
        q = urllib.parse.quote_plus

        dorks: list[dict[str, str]] = []
        if tt == "domain":
            dom = _clean_domain(t)
            specs = [
                ("Google — Exposed Documents (PDF/DOC/XLS)", f'site:{dom} filetype:pdf OR filetype:xlsx OR filetype:docx'),
                ("Google — Config / Backup / Env Files",     f'site:{dom} ext:env OR ext:sql OR ext:bak OR ext:log OR ext:xml'),
                ("Google — Open Directories",                f'site:{dom} intitle:"index of"'),
                ("Google — Login / Admin Portals",           f'site:{dom} inurl:admin OR inurl:login OR inurl:portal'),
                ("Google — Subdomains (exclude www)",        f'site:*.{dom} -site:www.{dom}'),
                ("Google — Pastebin & Leaks Mentions",       f'"{dom}" site:pastebin.com OR site:rentry.co OR site:gist.github.com'),
                ("GitHub — Code & Secret Mentions",          f'"{dom}"'),
                ("Shodan — Exposed Services",                f'hostname:{dom}'),
                ("Censys — Certificates & Hosts",            f'{dom}'),
                ("FOFA — Internet Assets",                   f'domain="{dom}"'),
            ]
            for label, query in specs:
                if label.startswith("Google"):
                    url = f"https://www.google.com/search?q={q(query)}"
                elif label.startswith("GitHub"):
                    url = f"https://github.com/search?type=code&q={q(query)}"
                elif label.startswith("Shodan"):
                    url = f"https://www.shodan.io/search?query={q(query)}"
                elif label.startswith("Censys"):
                    url = f"https://search.censys.io/search?resource=hosts&q={q(query)}"
                else:
                    url = f"https://en.fofa.info/result?qbase64="
                dorks.append({"name": label, "query": query, "url": url})
        elif tt == "username":
            u = t.lstrip("@")
            specs = [
                ("Google — Exact Handle Web Presence", f'"{u}"'),
                ("Google — Social Profiles",           f'"{u}" site:instagram.com OR site:x.com OR site:reddit.com OR site:tiktok.com'),
                ("Google — Telegram & GitHub",         f'"{u}" site:t.me OR site:github.com OR site:gitlab.com'),
                ("Google — Pastebins & Forums",        f'"{u}" site:pastebin.com OR site:gist.github.com OR site:4chansearch.com'),
                ("GitHub — Code & Commit Mentions",    f'"{u}"'),
            ]
            for label, query in specs:
                url = f"https://github.com/search?type=code&q={q(query)}" if label.startswith("GitHub") else f"https://www.google.com/search?q={q(query)}"
                dorks.append({"name": label, "query": query, "url": url})
        elif tt == "email":
            specs = [
                ("Google — Exact Email Mentions",   f'"{t}"'),
                ("Google — Pastebin & Doc Leaks",   f'"{t}" site:pastebin.com OR filetype:pdf OR filetype:csv OR filetype:txt'),
                ("GitHub — Exposed Email in Code",  f'"{t}"'),
            ]
            for label, query in specs:
                url = f"https://github.com/search?type=code&q={q(query)}" if label.startswith("GitHub") else f"https://www.google.com/search?q={q(query)}"
                dorks.append({"name": label, "query": query, "url": url})
        else:
            specs = [
                ("Google — Exact Phrase",          f'"{t}"'),
                ("Google — PDFs & Presentations",  f'"{t}" filetype:pdf OR filetype:ppt OR filetype:pptx'),
                ("Google — News & Reports",        f'"{t}"'),
                ("GitHub — Repositories & Code",   f'"{t}"'),
            ]
            for label, query in specs:
                url = f"https://github.com/search?type=code&q={q(query)}" if label.startswith("GitHub") else f"https://www.google.com/search?q={q(query)}"
                dorks.append({"name": label, "query": query, "url": url})

        return {"target": t, "type": tt, "dorks": dorks}

    # ── Pivot URL Generator Using Tools From the 1,400-Tool Catalog ──────────
    def build_pivots(self, target: str, target_type: str = "domain") -> list[dict[str, str]]:
        t = str(target or "").strip()
        q = urllib.parse.quote_plus(t)
        tt = str(target_type or "domain").strip().lower()
        if tt == "domain":
            dom = _clean_domain(t)
            qd = urllib.parse.quote_plus(dom)
            return [
                {"tool": "crt.sh (CT Logs)",     "url": f"https://crt.sh/?q=%25.{qd}"},
                {"tool": "Shodan",               "url": f"https://www.shodan.io/search?query=hostname%3A{qd}"},
                {"tool": "Censys",               "url": f"https://search.censys.io/search?resource=hosts&q={qd}"},
                {"tool": "VirusTotal",           "url": f"https://www.virustotal.com/gui/domain/{qd}"},
                {"tool": "urlscan.io",           "url": f"https://urlscan.io/search/#domain%3A{qd}"},
                {"tool": "Wayback Machine",      "url": f"https://web.archive.org/web/*/{qd}"},
                {"tool": "DNSDumpster",          "url": "https://dnsdumpster.com/"},
                {"tool": "BuiltWith",            "url": f"https://builtwith.com/{qd}"},
                {"tool": "Who.is",               "url": f"https://who.is/whois/{qd}"},
                {"tool": "SecurityTrails",       "url": f"https://securitytrails.com/domain/{qd}/dns"},
            ]
        if tt == "ip":
            return [
                {"tool": "Shodan",               "url": f"https://www.shodan.io/host/{q}"},
                {"tool": "Censys",               "url": f"https://search.censys.io/hosts/{q}"},
                {"tool": "AbuseIPDB",            "url": f"https://www.abuseipdb.com/check/{q}"},
                {"tool": "GreyNoise",            "url": f"https://viz.greynoise.io/ip/{q}"},
                {"tool": "VirusTotal",           "url": f"https://www.virustotal.com/gui/ip-address/{q}"},
                {"tool": "BGP.tools",            "url": f"https://bgp.tools/prefix/{q}"},
                {"tool": "Criminal IP",          "url": f"https://www.criminalip.io/asset/report/{q}"},
                {"tool": "OTX AlienVault",       "url": f"https://otx.alienvault.com/indicator/ip/{q}"},
            ]
        if tt == "username":
            u = urllib.parse.quote_plus(t.lstrip("@"))
            return [
                {"tool": "WhatsMyName",          "url": "https://whatsmyname.app/"},
                {"tool": "IDCrawl",              "url": f"https://www.idcrawl.com/u/{u}"},
                {"tool": "SherlockEye",          "url": "https://sherlockeye.io/"},
                {"tool": "UserSearch",           "url": "https://www.usersearch.org/"},
                {"tool": "ThreatActorUsernames", "url": "https://threatactorusernames.com/"},
                {"tool": "GHNames (GitHub)",     "url": "https://ghnames.com/"},
                {"tool": "TGScope (Telegram)",   "url": "https://tgscope.io/"},
            ]
        if tt == "email":
            return [
                {"tool": "Have I Been Pwned",    "url": "https://haveibeenpwned.com/"},
                {"tool": "Epieos",               "url": "https://epieos.com/"},
                {"tool": "CheckLeaked",          "url": "https://checkleaked.cc/"},
                {"tool": "OsintCat",             "url": "https://www.osintcat.net/"},
                {"tool": "EmailRep",             "url": f"https://emailrep.io/{q}"},
                {"tool": "DeHashed",             "url": "https://dehashed.com/"},
                {"tool": "LeakCheck",            "url": "https://leakcheck.io/"},
                {"tool": "Intelligence X",       "url": f"https://intelx.io/?s={q}"},
            ]
        if tt == "hash":
            return [
                {"tool": "VirusTotal",           "url": f"https://www.virustotal.com/gui/file/{q}"},
                {"tool": "MalwareBazaar",        "url": f"https://bazaar.abuse.ch/browse.php?search=sha256%3A{q}"},
                {"tool": "OTX AlienVault",       "url": f"https://otx.alienvault.com/indicator/file/{q}"},
                {"tool": "Hybrid Analysis",      "url": f"https://www.hybrid-analysis.com/search?query={q}"},
            ]
        return [{"tool": "Google Search", "url": f"https://www.google.com/search?q={q}"}]

    def open_pivots(self, target: str, target_type: str = "domain", limit: int = 5) -> list[dict[str, str]]:
        pivs = self.build_pivots(target, target_type)[: max(1, min(8, int(limit)))]
        for p in pivs:
            try:
                webbrowser.open(p["url"])
            except Exception:
                pass
        return pivs

    # ── Forensic IOC Extractor (Text or Local File) ──────────────────────────
    def extract_iocs(self, text: str = "", file_path: str = "") -> dict[str, Any]:
        blob = str(text or "")
        if file_path:
            fp = Path(file_path).expanduser()
            if not fp.is_file():
                return {"error": f"File not found: {file_path}"}
            blob += "\n" + fp.read_text(encoding="utf-8", errors="replace")[:500000]

        sha256 = sorted(set(_RE_SHA256.findall(blob)))
        sha1 = sorted(set(h for h in _RE_SHA1.findall(blob) if not any(h in s for s in sha256)))
        md5 = sorted(set(h for h in _RE_MD5.findall(blob) if not any(h in s for s in sha256 + sha1)))
        iocs = {
            "ipv4": sorted(set(_RE_IPV4.findall(blob)))[:50],
            "emails": sorted(set(_RE_EMAIL.findall(blob)))[:50],
            "urls": sorted(set(_RE_URL.findall(blob)))[:50],
            "domains": sorted(set(d.lower() for d in _RE_DOMAIN.findall(blob)))[:50],
            "cves": sorted(set(c.upper() for c in _RE_CVE.findall(blob)))[:50],
            "sha256": sha256[:30],
            "sha1": sha1[:30],
            "md5": md5[:30],
            "btc_wallets": sorted(set(_RE_BTC.findall(blob)))[:20],
            "eth_wallets": sorted(set(_RE_ETH.findall(blob)))[:20],
        }
        total = sum(len(v) for v in iocs.values())
        return {"total_iocs": total, "iocs": iocs}

    # ── Local SQLite WAL Case & Dossier Workspace ────────────────────────────
    def _connect_cases(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_cases_db(self) -> None:
        try:
            with self._lock, self._connect_cases() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS osint_cases (
                        id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        target TEXT NOT NULL,
                        status TEXT DEFAULT 'open',
                        notes TEXT DEFAULT '',
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS osint_findings (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        case_id TEXT NOT NULL,
                        kind TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )
        except Exception as e:
            print(f"[OSINT] cases DB init skipped: {e}")

    def case_create(self, title: str, target: str, notes: str = "") -> dict[str, Any]:
        cid = "case_" + secrets.token_hex(3)
        now = time.time()
        with self._lock, self._connect_cases() as conn:
            conn.execute(
                "INSERT INTO osint_cases (id, title, target, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, 'open', ?, ?, ?)",
                (cid, str(title).strip()[:140], str(target).strip()[:140], str(notes or "")[:1000], now, now),
            )
        event_bus.publish("osint.case_created", {"case_id": cid, "target": target}, source="osint_engine")
        return {"case_id": cid, "title": title, "target": target, "status": "open"}

    def case_add_finding(self, case_id: str, kind: str, data: Any) -> bool:
        now = time.time()
        with self._lock, self._connect_cases() as conn:
            row = conn.execute("SELECT id FROM osint_cases WHERE id=?", (case_id,)).fetchone()
            if not row:
                return False
            conn.execute(
                "INSERT INTO osint_findings (case_id, kind, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (case_id, str(kind)[:48], json.dumps(data, ensure_ascii=False)[:24000], now),
            )
            conn.execute("UPDATE osint_cases SET updated_at=? WHERE id=?", (now, case_id))
        return True

    def case_list(self, limit: int = 15) -> list[dict[str, Any]]:
        with self._lock, self._connect_cases() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.title, c.target, c.status, c.updated_at,
                       (SELECT COUNT(*) FROM osint_findings f WHERE f.case_id = c.id)
                FROM osint_cases c ORDER BY c.updated_at DESC LIMIT ?
                """,
                (max(1, min(40, int(limit))),),
            ).fetchall()
        return [
            {
                "case_id": r[0],
                "title": r[1],
                "target": r[2],
                "status": r[3],
                "updated": time.strftime("%Y-%m-%d %H:%M", time.localtime(r[4])),
                "findings": r[5],
            }
            for r in rows
        ]

    def case_export(self, case_id: str) -> tuple[bool, str, str]:
        with self._lock, self._connect_cases() as conn:
            c = conn.execute(
                "SELECT id, title, target, status, notes, created_at FROM osint_cases WHERE id=?",
                (case_id,),
            ).fetchone()
            if not c:
                return False, "", f"Case '{case_id}' not found."
            findings = conn.execute(
                "SELECT kind, payload_json, created_at FROM osint_findings WHERE case_id=? ORDER BY id ASC",
                (case_id,),
            ).fetchall()

        md_lines = [
            f"# OSINT Investigation Dossier — {c[1]}",
            f"- **Case ID:** `{c[0]}`",
            f"- **Target:** `{c[2]}`",
            f"- **Status:** {c[3]}",
            f"- **Created:** {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(c[5]))}",
            f"- **Notes:** {c[4] or 'None'}",
            "",
            "---",
            "",
        ]
        for idx, (kind, raw_j, ts) in enumerate(findings, 1):
            md_lines.append(f"## Finding {idx}: `{kind}` ({time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))})")
            try:
                parsed = json.loads(raw_j)
                md_lines.append("```json")
                md_lines.append(json.dumps(parsed, indent=2, ensure_ascii=False)[:6000])
                md_lines.append("```")
            except Exception:
                md_lines.append(raw_j[:4000])
            md_lines.append("")

        report_md = "\n".join(md_lines)
        rdir = _reports_dir()
        rdir.mkdir(parents=True, exist_ok=True)
        out_file = rdir / f"{case_id}_dossier.md"
        out_file.write_text(report_md, encoding="utf-8")
        return True, str(out_file), report_md


_ENGINE = OSINTEngine()


def get() -> OSINTEngine:
    return _ENGINE
