"""
plugins/phoneinfoga_osint.py — Global International Phone OSINT Pro v2 (240+ Countries).

Works for ANY international phone number worldwide (+1, +44, +91, +971, +49, +33,
+81, +61, +7, +55, +86, 00-prefixed IDD numbers, etc.) while keeping 100% ethical,
defensive, public-data-only standards:

  Layer 1 — Instant Offline Global Telecom Engine (240+ Countries, Zero API Keys):
    * Auto-normalizes `+`, `00` (IDD), spaces, hyphens, parentheses, and `tel:` URIs.
    * Validates E.164, International, National, RFC3966 formats via Google `phonenumbers`.
    * Extracts country name, ISO-2 code, line type (Mobile/Landline/VoIP/Toll-Free/
      Premium/Shared-Cost/Personal/UAN), original carrier, geographic region, timezones,
      and live calculated caller local time.
    * Global Defensive Fraud & Regulatory Classifier:
        - International Wangiri / high-toll callback & premium-rate detection (+1-809/829/849/
          900, +44-9, +49-900, +33-89, +61-190, +881/+882/+883 satellite/global networks).
        - VoIP / virtual number spoofing flags across all countries.
        - India (+91): 1,713-prefix DoT/TRAI database + TRAI 140 (telemarketing) & 160 (banking).
        - NANP (+1 US/CA), UK (+44), EU (+49/+33), AU (+61) special-number classification.

  Layer 2 — Global PhoneInfoga v2 Footprinting & Country-Adaptive Reputation Dorks:
    * All 45 official PhoneInfoga v2 dorks (21 disposable SMS providers, 10 global
      reputation/fraud checks, 7 directory/paste checks, 5 social platforms, 2 general/docs)
      PLUS country-adaptive reputation boards matched to the caller's actual country.

  Layer 3 — Multi-Provider Global Live Official API Enrichment (Isolated 25s Subprocess):
    * Automatically runs any configured official API in `.env` (zero crash if unset):
        - OVH Telecom REST API (free, auto-runs for +33/+32/+44/+34/+41)
        - Numverify / APILayer (`NUMVERIFY_API_KEY`)
        - AbstractAPI Phone Validation (`ABSTRACT_PHONE_API_KEY`)
        - Veriphone (`VERIPHONE_API_KEY`)
        - IPQualityScore Global Fraud/VoIP/Spam (`IPQS_API_KEY`)
        - Twilio Lookup v2 (`TWILIO_ACCOUNT_SID` + `TWILIO_AUTH_TOKEN`)
        - Google Custom Search Engine (`GOOGLE_API_KEY` + `GOOGLECSE_CX`)
    * Optional native `phoneinfoga.exe` subprocess hook (`action="binary_scan"`).

Mark-58/59 Guarantees:
  - Zero heavy imports at boot time (stdlib-only top level).
  - Isolated subprocess worker for all live HTTP calls (RAM freed immediately).
  - Dual loader compatibility: `TOOL` + `handler()` AND `PLUGIN` + `run()`.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from typing import Any

# Full ISO-3166-1 alpha-2 country names for major & worldwide regions
_COUNTRY_NAMES: dict[str, str] = {
    "AF": "Afghanistan", "AL": "Albania", "DZ": "Algeria", "AD": "Andorra", "AO": "Angola",
    "AR": "Argentina", "AM": "Armenia", "AU": "Australia", "AT": "Austria", "AZ": "Azerbaijan",
    "BS": "Bahamas", "BH": "Bahrain", "BD": "Bangladesh", "BB": "Barbados", "BY": "Belarus",
    "BE": "Belgium", "BZ": "Belize", "BJ": "Benin", "BT": "Bhutan", "BO": "Bolivia",
    "BA": "Bosnia and Herzegovina", "BW": "Botswana", "BR": "Brazil", "BN": "Brunei",
    "BG": "Bulgaria", "KH": "Cambodia", "CM": "Cameroon", "CA": "Canada", "CL": "Chile",
    "CN": "China", "CO": "Colombia", "CR": "Costa Rica", "HR": "Croatia", "CU": "Cuba",
    "CY": "Cyprus", "CZ": "Czechia", "DK": "Denmark", "DO": "Dominican Republic",
    "EC": "Ecuador", "EG": "Egypt", "SV": "El Salvador", "EE": "Estonia", "ET": "Ethiopia",
    "FI": "Finland", "FR": "France", "GE": "Georgia", "DE": "Germany", "GH": "Ghana",
    "GR": "Greece", "GD": "Grenada", "GT": "Guatemala", "GY": "Guyana", "HT": "Haiti",
    "HN": "Honduras", "HK": "Hong Kong", "HU": "Hungary", "IS": "Iceland", "IN": "India",
    "ID": "Indonesia", "IR": "Iran", "IQ": "Iraq", "IE": "Ireland", "IL": "Israel",
    "IT": "Italy", "JM": "Jamaica", "JP": "Japan", "JO": "Jordan", "KZ": "Kazakhstan",
    "KE": "Kenya", "KR": "South Korea", "KW": "Kuwait", "KG": "Kyrgyzstan", "LA": "Laos",
    "LV": "Latvia", "LB": "Lebanon", "LY": "Libya", "LI": "Liechtenstein", "LT": "Lithuania",
    "LU": "Luxembourg", "MO": "Macau", "MY": "Malaysia", "MV": "Maldives", "MT": "Malta",
    "MU": "Mauritius", "MX": "Mexico", "MD": "Moldova", "MC": "Monaco", "MN": "Mongolia",
    "ME": "Montenegro", "MA": "Morocco", "MM": "Myanmar", "NA": "Namibia", "NP": "Nepal",
    "NL": "Netherlands", "NZ": "New Zealand", "NI": "Nicaragua", "NG": "Nigeria",
    "MK": "North Macedonia", "NO": "Norway", "OM": "Oman", "PK": "Pakistan", "PA": "Panama",
    "PY": "Paraguay", "PE": "Peru", "PH": "Philippines", "PL": "Poland", "PT": "Portugal",
    "PR": "Puerto Rico", "QA": "Qatar", "RO": "Romania", "RU": "Russia", "RW": "Rwanda",
    "SA": "Saudi Arabia", "SN": "Senegal", "RS": "Serbia", "SG": "Singapore", "SK": "Slovakia",
    "SI": "Slovenia", "ZA": "South Africa", "ES": "Spain", "LK": "Sri Lanka", "SD": "Sudan",
    "SE": "Sweden", "CH": "Switzerland", "SY": "Syria", "TW": "Taiwan", "TJ": "Tajikistan",
    "TZ": "Tanzania", "TH": "Thailand", "TT": "Trinidad and Tobago", "TN": "Tunisia",
    "TR": "Turkey", "TM": "Turkmenistan", "TC": "Turks and Caicos", "UG": "Uganda",
    "UA": "Ukraine", "AE": "United Arab Emirates", "GB": "United Kingdom", "US": "United States",
    "UY": "Uruguay", "UZ": "Uzbekistan", "VE": "Venezuela", "VN": "Vietnam",
    "VG": "British Virgin Islands", "YE": "Yemen", "ZM": "Zambia", "ZW": "Zimbabwe",
}

# Publicly documented international high-toll / Wangiri callback advisory prefixes
_WANGIRI_NANP_AREA_CODES = {"268", "284", "473", "649", "767", "809", "829", "849", "876"}
_SATELLITE_GLOBAL_CC = {881, 882, 883, 870}

_DISPOSABLE_SITES: tuple[tuple[str, bool], ...] = (
    ("hs3x.com", False),
    ("receive-sms-now.com", True),
    ("smslisten.com", True),
    ("smsnumbersonline.com", True),
    ("freesmscode.com", True),
    ("catchsms.com", True),
    ("smstibo.com", True),
    ("smsreceiving.com", True),
    ("getfreesmsnumber.com", True),
    ("sellaite.com", True),
    ("receive-sms-online.info", True),
    ("receivesmsonline.com", True),
    ("receive-a-sms.com", True),
    ("sms-receive.net", True),
    ("receivefreesms.com", True),
    ("receive-sms.com", True),
    ("receivetxt.com", True),
    ("freephonenum.com", True),
    ("freesmsverification.com", True),
    ("receive-sms-online.com", True),
    ("smslive.co", True),
)

_INDIVIDUAL_SITES: tuple[tuple[str, str], ...] = (
    ("numinfo.net", "all"),
    ("sync.me", "all"),
    ("whocallsyou.de", "raw_local"),
    ("pastebin.com", "all"),
    ("whycall.me", "all"),
    ("locatefamily.com", "all"),
    ("spytox.com", "raw_local"),
)

_SOCIAL_SITES: tuple[str, ...] = (
    "facebook.com",
    "twitter.com",
    "linkedin.com",
    "instagram.com",
    "vk.com",
)

# Country-adaptive public spam/scam reputation boards
_COUNTRY_REPUTATION_SITES: dict[str, tuple[str, ...]] = {
    "US": ("800notes.com", "whocallsme.com", "shouldianswer.com", "tellows.com", "bbb.org"),
    "CA": ("800notes.com", "yellowpages.ca", "shouldianswer.com", "tellows.ca"),
    "GB": ("who-called.co.uk", "tellows.co.uk", "shouldianswer.co.uk", "ukphonebook.com"),
    "IN": ("tellows.in", "shouldianswer.in", "spamcalls.net", "consumercomplaints.in"),
    "DE": ("tellows.de", "whocallsyou.de", "cleverdialer.de", "spamcalls.net"),
    "FR": ("tellows.fr", "signal-arnaques.com", "numeroinconnu.fr", "spamcalls.net"),
    "AU": ("reverseaustralia.com", "tellows.com.au", "shouldianswer.com", "spamcalls.net"),
    "ES": ("tellows.es", "listaspam.com", "spamcalls.net"),
    "IT": ("tellows.it", "tellows.com", "chi-chiama.it", "spamcalls.net"),
    "AE": ("tellows.com", "spamcalls.net", "unknownphone.com"),
    "JP": ("jpnumber.com", "telnavi.jp", "tellows.jp"),
    "BR": ("tellows.com.br", "quemperturba.com.br", "spamcalls.net"),
    "RU": ("neberitrubku.ru", "zvonili.com", "spamcalls.net"),
}
_DEFAULT_GLOBAL_REPUTATION = ("tellows.com", "shouldianswer.com", "spamcalls.net", "unknownphone.com")

_OVH_COUNTRIES: dict[int, str] = {33: "fr", 32: "be", 44: "gb", 34: "es", 41: "ch"}

_PREFIX_CACHE: dict[str, Any] | None = None


def _project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _prefix_db_path() -> Path:
    return _project_root() / "data" / "in_mob_prefix_db.json"


def _load_env_map() -> dict[str, str]:
    merged: dict[str, str] = {}
    env_file = _project_root() / ".env"
    if env_file.is_file():
        try:
            for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                key = k.strip()
                val = v.strip().strip('"').strip("'")
                if key:
                    merged[key] = val
        except Exception:
            pass
    for k, v in os.environ.items():
        if v:
            merged[k] = v
    return merged


def _get_env(key: str) -> str:
    return _load_env_map().get(key, "").strip()


def _load_prefix_db() -> dict[str, Any]:
    global _PREFIX_CACHE
    if _PREFIX_CACHE is not None:
        return _PREFIX_CACHE
    p = _prefix_db_path()
    if p.is_file():
        try:
            _PREFIX_CACHE = json.loads(p.read_text(encoding="utf-8"))
            return _PREFIX_CACHE
        except Exception:
            pass
    return {"total_prefixes": 0, "prefixes": {}}


def _find_phoneinfoga_binary() -> str:
    root = _project_root()
    for c in (root / "bin" / "phoneinfoga.exe", root / "bin" / "phoneinfoga", root / "phoneinfoga.exe"):
        if c.is_file():
            return str(c)
    return shutil.which("phoneinfoga") or ""


def _desktop_notify(title: str, message: str) -> None:
    try:
        from plyer import notification  # type: ignore

        notification.notify(
            title=str(title)[:64],
            message=str(message)[:240],
            app_name="Global Phone OSINT Pro",
            timeout=6,
        )
    except Exception:
        pass


def _normalize_input_number(raw: str) -> str:
    """Clean tel: URIs, Unicode spaces, and international 00-prefix dialing."""
    s = str(raw or "").strip()
    if s.lower().startswith("tel:"):
        s = s[4:].strip()
    s = re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff]", "", s)
    # Convert international 00<country>... format to +<country>...
    compact = re.sub(r"[\s\-().]+", "", s)
    if compact.startswith("00") and len(compact) >= 9 and compact[2:].isdigit():
        return "+" + compact[2:]
    return s


def _local_time_for_tz(tz_list: list[str]) -> str | None:
    if not tz_list:
        return None
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(tz_list[0])
        return datetime.now(tz).strftime("%Y-%m-%d %H:%M %Z")
    except Exception:
        return datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _google_url(dork: str) -> str:
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(dork)


def _dork_item(e164: str, dork: str) -> dict[str, str]:
    return {"number": e164, "dork": dork, "url": _google_url(dork)}


def build_global_phoneinfoga_dorks(num_info: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Full PhoneInfoga v2 GoogleSearch dorks + Country-Adaptive Global Reputation Dorks."""
    e164 = num_info["e164"]
    intl = num_info["international"]
    raw_local = num_info["raw_local"]
    local = num_info["local"]
    country = str(num_info.get("country") or "").upper()

    disposable = [
        _dork_item(
            e164,
            f'site:{site} intext:"{intl}" OR intext:"{raw_local}"' if inc_loc else f'site:{site} intext:"{intl}"',
        )
        for site, inc_loc in _DISPOSABLE_SITES
    ]

    individuals = [
        _dork_item(
            e164,
            f'site:{site} intext:"{raw_local}"'
            if mode == "raw_local"
            else f'site:{site} intext:"{intl}" OR intext:"{e164}" OR intext:"{raw_local}"',
        )
        for site, mode in _INDIVIDUAL_SITES
    ]

    social_media = [
        _dork_item(e164, f'site:{site} intext:"{intl}" OR intext:"{e164}" OR intext:"{raw_local}"')
        for site in _SOCIAL_SITES
    ]

    # Core PhoneInfoga v2 reputation dorks
    reputation_queries = [
        f'site:whosenumber.info intext:"{e164}" intitle:"who called"',
        f'intitle:"Phone Fraud" intext:"{intl}" OR intext:"{e164}" OR intext:"{raw_local}"',
        f'site:findwhocallsme.com intext:"{e164}" OR intext:"{intl}"',
        f'site:yellowpages.ca intext:"{e164}"',
        f'site:phonenumbers.ie intext:"{e164}"',
        f'site:who-calledme.com intext:"{e164}"',
        f'site:usphonesearch.net intext:"{raw_local}"',
        f'site:whocalled.us inurl:"{raw_local}"',
        f'site:quinumero.info intext:"{raw_local}" OR intext:"{intl}"',
        f'site:uk.popularphotolook.com inurl:"{raw_local}"',
    ]
    reputation = [_dork_item(e164, q) for q in reputation_queries]

    # Country-adaptive regional reputation boards for the caller's actual country
    regional_sites = _COUNTRY_REPUTATION_SITES.get(country, _DEFAULT_GLOBAL_REPUTATION)
    country_reputation = [
        _dork_item(e164, f'site:{site} intext:"{e164}" OR intext:"{intl}" OR intext:"{raw_local}"')
        for site in regional_sites
    ]

    doc_group = "(ext:doc OR ext:docx OR ext:odt OR ext:pdf OR ext:rtf OR ext:ppt OR ext:pptx OR ext:csv OR ext:txt OR ext:xls)"
    general = [
        _dork_item(e164, f'intext:"{intl}" OR intext:"{e164}" OR intext:"{raw_local}" OR intext:"{local}"'),
        _dork_item(e164, f'{doc_group} intext:"{intl}" OR intext:"{e164}" OR intext:"{raw_local}"'),
    ]

    return {
        "country_reputation": country_reputation,
        "reputation": reputation,
        "disposable_providers": disposable,
        "general": general,
        "social_media": social_media,
        "individuals": individuals,
    }


def _classify_global_regulatory(
    country_code: int, region_code: str, raw_local: str, line_type: str
) -> dict[str, Any]:
    """Worldwide regulatory, premium-rate, Wangiri, VoIP & regional telecom classifier."""
    digits = re.sub(r"\D+", "", raw_local)
    out: dict[str, Any] = {
        "category": "STANDARD",
        "regional_detail": None,
        "flags": [],
        "risk_points": 0,
    }

    # Global Satellite / Non-Geographic Networks
    if country_code in _SATELLITE_GLOBAL_CC:
        out["category"] = "GLOBAL_SATELLITE_OR_NONGEO"
        out["flags"].append(f"International satellite/non-geographic network (+{country_code}) — very high callback cost")
        out["risk_points"] += 40

    # Global Line-Type Risk Checks (Applies to ALL 240+ countries)
    if line_type == "VOIP":
        out["flags"].append("VoIP / virtual internet number — higher caller-ID spoofing & disposable risk")
        out["risk_points"] += 30
    elif line_type == "PREMIUM_RATE":
        out["category"] = "PREMIUM_RATE"
        out["flags"].append("Premium-rate number — calling back may incur heavy per-minute charges")
        out["risk_points"] += 45
    elif line_type == "SHARED_COST":
        out["flags"].append("Shared-cost service number")
        out["risk_points"] += 15
    elif line_type == "TOLL_FREE":
        out["category"] = "TOLL_FREE"

    # Region-Specific Public Telecom Rules
    if region_code == "IN" or country_code == 91:
        if digits.startswith("140") and len(digits) == 10:
            out["category"] = "INDIA_TRAI_140_TELEMARKETING"
            out["flags"].append("India TRAI 140 series: registered telemarketing / promotional caller")
            out["risk_points"] += 35
        elif digits.startswith("160") and len(digits) == 10:
            out["category"] = "INDIA_TRAI_160_SERVICE_BANKING"
            out["flags"].append("India TRAI 160 series: verified banking / financial / government service call")
        elif len(digits) == 10 and digits[0] in ("6", "7", "8", "9"):
            rec = _load_prefix_db().get("prefixes", {}).get(digits[:4])
            if rec:
                out["regional_detail"] = {"source": "India DoT/TRAI 4-digit prefix DB", "prefix": digits[:4], **rec}
    elif country_code == 1 and len(digits) == 10:
        npa = digits[:3]
        if npa == "900":
            out["category"] = "NANP_900_PREMIUM"
            out["flags"].append("NANP +1-900 pay-per-call premium number")
            out["risk_points"] += 45
        elif npa in _WANGIRI_NANP_AREA_CODES:
            out["category"] = "NANP_HIGH_TOLL_ADVISORY"
            out["flags"].append(f"NANP area code +{country_code}-{npa} (non-US Caribbean/international toll; common in Wangiri missed-call advisories)")
            out["risk_points"] += 25
        elif digits[3:6] == "555":
            out["category"] = "NANP_RESERVED_TEST"
            out["flags"].append("Contains NANP 555 exchange (often fictional/test/directory assistance)")
    elif country_code == 44:
        if digits.startswith("9"):
            out["category"] = "UK_PREMIUM_09"
            out["flags"].append("UK 09 premium-rate service range")
            out["risk_points"] += 45
        elif digits.startswith(("70", "56")):
            out["flags"].append("UK personal numbering (070) or VoIP (056) range")
            out["risk_points"] += 25
    elif country_code == 49 and digits.startswith("900"):
        out["category"] = "DE_PREMIUM_0900"
        out["flags"].append("Germany 0900 premium-rate service number")
        out["risk_points"] += 45
    elif country_code == 33 and digits.startswith("89"):
        out["category"] = "FR_PREMIUM_089"
        out["flags"].append("France 089x premium-rate service number")
        out["risk_points"] += 45
    elif country_code == 61 and digits.startswith("190"):
        out["category"] = "AU_PREMIUM_190"
        out["flags"].append("Australia 190x premium-rate service number")
        out["risk_points"] += 45

    return out


def _offline_global_scan(raw_number: str, default_region: str = "") -> dict[str, Any]:
    """Layer 1: Universal 240+ country offline telecom analyzer."""
    try:
        import phonenumbers  # type: ignore
        from phonenumbers import carrier, geocoder, timezone  # type: ignore
    except ImportError:
        return {
            "ok": False,
            "error": "phonenumbers library is not installed. Run: pip install phonenumbers",
        }

    cleaned = _normalize_input_number(raw_number)
    if not cleaned:
        return {"ok": False, "error": "Missing phone_number parameter."}

    parsed = None
    region_hint = str(default_region or "").strip().upper() or None

    # 1. If number starts with '+', parse purely internationally (region=None)
    if cleaned.startswith("+"):
        try:
            parsed = phonenumbers.parse(cleaned, None)
        except Exception as exc:
            return {"ok": False, "error": f"Could not parse international number '{cleaned}': {exc}"}
    else:
        # 2. Try explicit default_region if provided, else try '+' prefix first, then fallback IN/US
        attempts: list[tuple[str, str | None]] = []
        if region_hint:
            attempts.append((cleaned, region_hint))
        digits_only = re.sub(r"\D+", "", cleaned)
        if len(digits_only) >= 11:
            attempts.append(("+" + digits_only, None))
        attempts.extend([(cleaned, "IN"), (cleaned, "US"), (cleaned, "GB")])

        last_err = ""
        for cand, reg in attempts:
            try:
                p_try = phonenumbers.parse(cand, reg)
                if phonenumbers.is_valid_number(p_try):
                    parsed = p_try
                    break
                if parsed is None and phonenumbers.is_possible_number(p_try):
                    parsed = p_try
            except Exception as exc:
                last_err = str(exc)

        if parsed is None:
            return {
                "ok": False,
                "error": f"Could not parse '{raw_number}'. Include the country code (e.g. +1..., +44..., +91...). ({last_err})",
            }

    is_valid = phonenumbers.is_valid_number(parsed)
    is_possible = phonenumbers.is_possible_number(parsed)
    e164 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    intl = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
    local = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL)
    rfc3966 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.RFC3966)
    raw_local = str(parsed.national_number)
    cc = int(parsed.country_code)
    region_code = phonenumbers.region_code_for_number(parsed) or (region_hint or "ZZ")
    country_name = _COUNTRY_NAMES.get(region_code, region_code)
    geo = geocoder.description_for_number(parsed, "en") or country_name
    op_lib = carrier.name_for_number(parsed, "en") or ""
    tzs = list(timezone.time_zones_for_number(parsed) or [])
    local_time_now = _local_time_for_tz(tzs)

    tmap = {
        phonenumbers.PhoneNumberType.MOBILE: "MOBILE",
        phonenumbers.PhoneNumberType.FIXED_LINE: "FIXED_LINE",
        phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE: "FIXED_OR_MOBILE",
        phonenumbers.PhoneNumberType.TOLL_FREE: "TOLL_FREE",
        phonenumbers.PhoneNumberType.VOIP: "VOIP",
        phonenumbers.PhoneNumberType.PREMIUM_RATE: "PREMIUM_RATE",
        phonenumbers.PhoneNumberType.SHARED_COST: "SHARED_COST",
        phonenumbers.PhoneNumberType.PERSONAL_NUMBER: "PERSONAL_NUMBER",
        phonenumbers.PhoneNumberType.PAGER: "PAGER",
        phonenumbers.PhoneNumberType.UAN: "UAN",
        phonenumbers.PhoneNumberType.VOICEMAIL: "VOICEMAIL",
    }
    line_type = tmap.get(phonenumbers.number_type(parsed), "UNKNOWN")

    reg_meta = _classify_global_regulatory(cc, region_code, raw_local, line_type)
    reg_det = reg_meta.get("regional_detail") or {}

    best_operator = reg_det.get("operator") or op_lib or "Unknown / Ported"
    best_location = reg_det.get("circle") or geo or country_name

    risk_score = int(reg_meta.get("risk_points", 0))
    flags = list(reg_meta.get("flags", []))
    if not is_valid:
        risk_score += 40
        flags.append("Fails international E.164 telecom validity check")

    risk_score = min(100, risk_score)
    risk_level = "HIGH" if risk_score >= 50 else ("MEDIUM" if risk_score >= 25 else "LOW")

    return {
        "ok": True,
        "input": raw_number,
        "valid": is_valid,
        "possible": is_possible,
        "e164": e164,
        "international": intl,
        "local": local,
        "raw_local": raw_local,
        "rfc3966": rfc3966,
        "country_code": cc,
        "country": region_code,
        "country_name": country_name,
        "line_type": line_type,
        "carrier": best_operator,
        "carrier_libphonenumber": op_lib or None,
        "location_or_circle": best_location,
        "geocoder_location": geo,
        "timezones": tzs,
        "caller_local_time": local_time_now,
        "regulatory": reg_meta,
        "defensive_risk": {"score": risk_score, "level": risk_level, "flags": flags},
        "note": "Public international telecom allocation metadata (ported numbers may show original carrier unless a live lookup API is configured).",
    }


_REMOTE_GLOBAL_WORKER = r"""
import base64, json, sys, urllib.parse, urllib.request

payload = json.loads(sys.stdin.read())
e164 = payload["e164"]
e164_no_plus = e164.lstrip("+")
intl = payload["international"]
raw_local = payload["raw_local"]
ovh_country = payload.get("ovh_country") or ""
keys = payload.get("keys") or {}

out = {
    "scanners_run": [],
    "ovh": None,
    "numverify": None,
    "abstractapi": None,
    "veriphone": None,
    "ipqualityscore": None,
    "twilio_lookup": None,
    "google_cse": None,
}

def _get_json(url, headers=None, timeout=9.0):
    req = urllib.request.Request(url, headers={"User-Agent": "GlobalPhoneOSINTPro/2.1", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))

# 1. OVH Telecom Free Official API (FR/BE/GB/ES/CH)
if ovh_country and len(raw_local) >= 6:
    out["scanners_run"].append("ovh")
    try:
        rows = _get_json(f"https://api.ovh.com/1.0/telephony/number/detailedZones?country={ovh_country}", timeout=8.0)
        asked = raw_local[:6] + "xxxx"
        matched = next((r for r in rows if str(r.get("number", "")) == asked), None)
        out["ovh"] = (
            {"found": True, "number_range": matched.get("number"), "city": matched.get("city"), "zip_code": matched.get("zipCode")}
            if matched
            else {"found": False}
        )
    except Exception as exc:
        out["ovh"] = {"found": False, "error": str(exc)[:140]}

# 2. Numverify / APILayer (Global)
if keys.get("NUMVERIFY_API_KEY"):
    out["scanners_run"].append("numverify")
    try:
        out["numverify"] = _get_json(
            f"https://api.apilayer.com/number_verification/validate?number={urllib.parse.quote(e164_no_plus)}",
            headers={"apikey": keys["NUMVERIFY_API_KEY"]},
        )
    except Exception as exc:
        out["numverify"] = {"error": str(exc)[:150]}

# 3. AbstractAPI Global Phone Validation
if keys.get("ABSTRACT_PHONE_API_KEY"):
    out["scanners_run"].append("abstractapi")
    try:
        out["abstractapi"] = _get_json(
            f"https://phonevalidation.abstractapi.com/v1/?api_key={urllib.parse.quote(keys['ABSTRACT_PHONE_API_KEY'])}&phone={urllib.parse.quote(e164_no_plus)}"
        )
    except Exception as exc:
        out["abstractapi"] = {"error": str(exc)[:150]}

# 4. Veriphone Global API
if keys.get("VERIPHONE_API_KEY"):
    out["scanners_run"].append("veriphone")
    try:
        out["veriphone"] = _get_json(
            f"https://api.veriphone.io/v2/verify?phone={urllib.parse.quote(e164)}&key={urllib.parse.quote(keys['VERIPHONE_API_KEY'])}"
        )
    except Exception as exc:
        out["veriphone"] = {"error": str(exc)[:150]}

# 5. IPQualityScore Global Fraud / VoIP / Active / Spammer API
if keys.get("IPQS_API_KEY"):
    out["scanners_run"].append("ipqualityscore")
    try:
        raw_ipqs = _get_json(
            f"https://www.ipqualityscore.com/api/json/phone/{urllib.parse.quote(keys['IPQS_API_KEY'])}/{urllib.parse.quote(e164_no_plus)}"
        )
        out["ipqualityscore"] = {
            k: raw_ipqs.get(k)
            for k in (
                "valid", "active", "fraud_score", "recent_abuse", "VOIP", "prepaid",
                "risky", "spammer", "carrier", "line_type", "country", "region", "city",
                "leaked", "do_not_call",
            )
            if k in raw_ipqs
        }
    except Exception as exc:
        out["ipqualityscore"] = {"error": str(exc)[:150]}

# 6. Twilio Lookup v2 Official Global Carrier API
if keys.get("TWILIO_ACCOUNT_SID") and keys.get("TWILIO_AUTH_TOKEN"):
    out["scanners_run"].append("twilio_lookup")
    try:
        creds = base64.b64encode(f"{keys['TWILIO_ACCOUNT_SID']}:{keys['TWILIO_AUTH_TOKEN']}".encode("utf-8")).decode("ascii")
        out["twilio_lookup"] = _get_json(
            f"https://lookups.twilio.com/v2/PhoneNumbers/{urllib.parse.quote(e164)}?Fields=line_type_intelligence",
            headers={"Authorization": f"Basic {creds}"},
        )
    except Exception as exc:
        out["twilio_lookup"] = {"error": str(exc)[:150]}

# 7. Google Custom Search Engine (Global Web Footprints)
if keys.get("GOOGLE_API_KEY") and keys.get("GOOGLECSE_CX"):
    out["scanners_run"].append("googlecse")
    try:
        q = urllib.parse.quote_plus(f'"{intl}" OR "{e164}" OR "{raw_local}"')
        data = _get_json(
            f"https://www.googleapis.com/customsearch/v1?key={urllib.parse.quote(keys['GOOGLE_API_KEY'])}&cx={urllib.parse.quote(keys['GOOGLECSE_CX'])}&q={q}&num=8"
        )
        items = [{"title": it.get("title", ""), "url": it.get("link", "")} for it in (data.get("items") or [])]
        out["google_cse"] = {
            "total_results": int((data.get("searchInformation") or {}).get("totalResults") or 0),
            "shown": len(items),
            "items": items,
        }
    except Exception as exc:
        out["google_cse"] = {"error": str(exc)[:150]}

print(json.dumps({"ok": True, "remote": out}, ensure_ascii=False))
"""


def _run_subprocess(cmd: list[str], stdin_data: str | None = None, timeout_s: int = 25) -> tuple[int, str, str]:
    kwargs: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": max(5, min(40, int(timeout_s))),
    }
    if stdin_data is not None:
        kwargs["input"] = stdin_data
    if platform.system() == "Windows":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(cmd, **kwargs)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _configured_api_keys() -> dict[str, str]:
    key_names = (
        "NUMVERIFY_API_KEY",
        "ABSTRACT_PHONE_API_KEY",
        "VERIPHONE_API_KEY",
        "IPQS_API_KEY",
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "GOOGLE_API_KEY",
        "GOOGLECSE_CX",
    )
    return {k: _get_env(k) for k in key_names if _get_env(k)}


def _run_global_remote_scanners(local_info: dict[str, Any]) -> dict[str, Any]:
    ovh_country = _OVH_COUNTRIES.get(int(local_info.get("country_code") or 0), "")
    keys = _configured_api_keys()

    if not (ovh_country or keys):
        return {
            "scanners_run": [],
            "note": (
                "Global offline telecom analysis + country-adaptive PhoneInfoga dorks completed. "
                "Add any optional official key in .env (NUMVERIFY_API_KEY, ABSTRACT_PHONE_API_KEY, "
                "VERIPHONE_API_KEY, IPQS_API_KEY, TWILIO_ACCOUNT_SID/TOKEN, or GOOGLE_API_KEY+GOOGLECSE_CX) "
                "for live global ported-carrier and fraud-score enrichment."
            ),
        }

    payload = {
        "e164": local_info["e164"],
        "international": local_info["international"],
        "raw_local": local_info["raw_local"],
        "ovh_country": ovh_country,
        "keys": keys,
    }
    try:
        rc, out, err = _run_subprocess([sys.executable, "-c", _REMOTE_GLOBAL_WORKER], json.dumps(payload), timeout_s=25)
        for ln in reversed([x.strip() for x in out.splitlines() if x.strip()]):
            if ln.startswith("{") and ln.endswith("}"):
                parsed = json.loads(ln)
                if parsed.get("ok"):
                    return parsed["remote"]
        return {"error": (err or out or f"Exit {rc}")[:180]}
    except subprocess.TimeoutExpired:
        return {"error": "Global remote scanner timed out after 25s."}
    except Exception as exc:
        return {"error": str(exc)[:180]}


def _make_result(status: str, data: dict[str, Any], spoken: str, *, player=None, panel_title: str = "") -> dict[str, Any]:
    clean = " ".join(str(spoken or "").split())
    res = {"plugin": "phoneinfoga_osint", "status": status, "data": data, "spoken_summary": clean}
    if player is not None:
        try:
            if hasattr(player, "show_content") and panel_title:
                player.show_content(panel_title, json.dumps(data, indent=2, ensure_ascii=False)[:12000])
        except Exception:
            pass
        try:
            if hasattr(player, "write_log"):
                player.write_log(f"FRIDAY: {clean}")
        except Exception:
            pass
    return res


def handler(parameters: dict, player=None, session_memory=None) -> dict:
    p = dict(parameters or {})
    action = str(p.get("action") or "scan").strip().lower()
    raw_num = str(p.get("phone_number") or p.get("number") or "").strip()
    region = str(p.get("default_region") or "").strip().upper()

    if action == "stats":
        db = _load_prefix_db()
        keys = _configured_api_keys()
        data = {
            "scope": "Global International (240+ countries & territories)",
            "india_prefixes_indexed": db.get("total_prefixes", 0),
            "country_adaptive_reputation_boards": sorted(_COUNTRY_REPUTATION_SITES.keys()),
            "core_phoneinfoga_dorks": 45,
            "live_scanners_supported": [
                "ovh (free auto for FR/BE/GB/ES/CH)",
                "numverify",
                "abstractapi",
                "veriphone",
                "ipqualityscore",
                "twilio_lookup",
                "googlecse",
                "native_phoneinfoga_binary",
            ],
            "active_api_keys_in_env": sorted(keys.keys()),
            "native_phoneinfoga_binary": _find_phoneinfoga_binary() or "not installed (built-in pure-Python global engine active)",
        }
        spoken = (
            f"Global Phone OSINT Pro is ready for all 240 plus countries with offline carrier, timezone, "
            f"Wangiri and VoIP risk checks, {db.get('total_prefixes', 0)} Indian prefixes, and 7 global API connectors."
        )
        return _make_result("ok", data, spoken, player=player, panel_title="Global Phone OSINT Pro — Status")

    if action == "batch_scan":
        nums = p.get("phone_numbers") or []
        if isinstance(nums, str):
            nums = [x.strip() for x in re.split(r"[,;\n]+", nums) if x.strip()]
        if not nums:
            return _make_result("error", {"error": "Provide phone_numbers list for batch_scan."}, "Please provide a list of international phone numbers to scan.", player=player)
        results = [_offline_global_scan(str(n), default_region=region) for n in nums[:25]]
        valid_n = sum(1 for r in results if r.get("valid"))
        high_n = sum(1 for r in results if (r.get("defensive_risk") or {}).get("level") == "HIGH")
        data = {"total": len(results), "valid": valid_n, "high_risk": high_n, "results": results}
        spoken = (
            f"Batch scanned {len(results)} international numbers: {valid_n} are valid telecom numbers "
            f"and {high_n} were flagged as high defensive risk."
        )
        return _make_result("ok", data, spoken, player=player, panel_title=f"Global Batch Phone Scan ({len(results)})")

    if not raw_num:
        return _make_result(
            "error",
            {"error": "Missing phone_number parameter."},
            "Please provide any international phone number with its country code to scan.",
            player=player,
        )

    local = _offline_global_scan(raw_num, default_region=region)
    if not local.get("ok"):
        return _make_result("error", local, f"Global phone scan failed: {local.get('error')}.", player=player)

    if action == "quick":
        risk = local["defensive_risk"]
        if risk["level"] in ("HIGH", "MEDIUM") and risk["flags"]:
            _desktop_notify(f"Phone OSINT Alert — {risk['level']} RISK", f"{local['international']}: {risk['flags'][0]}")
        spoken = (
            f"{local['international']} is a {'valid' if local['valid'] else 'invalid'} {local['line_type'].lower().replace('_', ' ')} "
            f"number in {local['location_or_circle']}, {local['country_name']} ({local['carrier']}). "
            f"Defensive risk is {risk['level'].lower()} ({risk['score']} out of 100)."
        )
        return _make_result("ok", local, spoken, player=player, panel_title=f"Global Quick Scan: {local['e164']}")

    dorks = build_global_phoneinfoga_dorks(local)

    if action in ("dorks", "open_dorks"):
        cat = str(p.get("category") or "country_reputation").strip().lower()
        selected = dorks.get(cat) or dorks["country_reputation"]
        opened = 0
        if action == "open_dorks" or bool(p.get("open_browser", False)):
            limit = max(1, min(6, int(p.get("limit") or 3)))
            for item in selected[:limit]:
                try:
                    webbrowser.open(item["url"])
                    opened += 1
                except Exception:
                    pass
        total_d = sum(len(v) for v in dorks.values())
        data = {
            "number": local["e164"],
            "country": local["country_name"],
            "category": cat,
            "total_dorks": total_d,
            "opened_in_browser": opened,
            "dorks": selected if cat in dorks else dorks,
        }
        spoken = (
            f"Generated {total_d} international footprinting dorks for {local['international']} ({local['country_name']}). "
            + (f"Opened the top {opened} {cat} searches in your browser." if opened else f"Displayed {cat} links on your panel.")
        )
        return _make_result("ok", data, spoken, player=player, panel_title=f"Global Phone Dorks: {local['e164']}")

    if action == "binary_scan":
        bin_path = _find_phoneinfoga_binary()
        if not bin_path:
            return _make_result(
                "error",
                {"error": "phoneinfoga.exe not found in bin/ or PATH. Use action='scan' for the built-in global Python engine."},
                "No native phoneinfoga.exe binary was found; use scan mode for the built-in global engine.",
                player=player,
            )
        try:
            rc, out, err = _run_subprocess([bin_path, "scan", "-n", local["e164"]], timeout_s=25)
            data = {"binary": bin_path, "exit_code": rc, "output": (out or err)[:6000]}
            return _make_result(
                "ok" if rc == 0 else "error",
                data,
                f"Native PhoneInfoga binary scan finished for {local['international']} with exit code {rc}.",
                player=player,
                panel_title=f"PhoneInfoga Binary: {local['e164']}",
            )
        except subprocess.TimeoutExpired:
            return _make_result("error", {"error": "phoneinfoga.exe timed out after 25s."}, "Native PhoneInfoga scan timed out.", player=player)

    # Full Global Scan (Offline 240+ Country + Regulatory + Country-Adaptive Dorks + All Configured Global APIs)
    remote = _run_global_remote_scanners(local)
    risk = local["defensive_risk"]

    # Merge IPQualityScore fraud score into defensive risk if IPQS API was configured!
    ipqs = remote.get("ipqualityscore") if isinstance(remote, dict) else None
    if isinstance(ipqs, dict) and isinstance(ipqs.get("fraud_score"), (int, float)):
        fs = int(ipqs["fraud_score"])
        if fs > risk["score"]:
            risk["score"] = min(100, fs)
            risk["level"] = "HIGH" if fs >= 75 else ("MEDIUM" if fs >= 40 else "LOW")
        if ipqs.get("spammer"):
            risk["flags"].append("IPQualityScore: flagged as known spammer")
        if ipqs.get("VOIP"):
            risk["flags"].append("IPQualityScore: confirmed VoIP line")
        if ipqs.get("carrier") and local["carrier"] == "Unknown / Ported":
            local["carrier"] = str(ipqs["carrier"])

    # Backfill live carrier from Numverify/Veriphone/AbstractAPI/Twilio if available
    for prov_key in ("numverify", "veriphone", "abstractapi"):
        pv = remote.get(prov_key) if isinstance(remote, dict) else None
        if isinstance(pv, dict) and pv.get("carrier") and local["carrier"] == "Unknown / Ported":
            local["carrier"] = str(pv["carrier"])

    if risk["level"] in ("HIGH", "MEDIUM") and risk["flags"]:
        _desktop_notify(f"Global Phone OSINT — {risk['level']} RISK", f"{local['international']}: {risk['flags'][0]}")

    total_dorks = sum(len(v) for v in dorks.values())
    full_report = {
        "global_telecom": local,
        "remote_scanners": remote,
        "dorks_summary": {k: len(v) for k, v in dorks.items()},
        "country_reputation_dorks": dorks["country_reputation"],
        "top_global_reputation_dorks": dorks["reputation"][:5],
        "top_disposable_dorks": dorks["disposable_providers"][:5],
        "general_dorks": dorks["general"],
    }

    tz_note = f" Local time there is {local['caller_local_time']}." if local.get("caller_local_time") else ""
    flag_note = f" Alert: {risk['flags'][0]}." if risk["flags"] else f" Defensive risk is {risk['level'].lower()} with {total_dorks} global footprinting dorks ready."
    spoken = (
        f"Global scan for {local['international']}: valid {local['line_type'].lower().replace('_', ' ')} number from "
        f"{local['location_or_circle']}, {local['country_name']} ({local['carrier']}).{tz_note}{flag_note}"
        if local["valid"]
        else f"{raw_num} failed global E.164 telecom validation ({local['country_name']}). Check the digits or country code."
    )
    return _make_result("ok", full_report, spoken, player=player, panel_title=f"Global Phone OSINT: {local['e164']} ({local['country']})")


def run(parameters: dict, player=None, session_memory=None) -> str:
    res = handler(parameters, player=player, session_memory=session_memory)
    return str(res.get("spoken_summary") or "Done.")


_SCHEMA = {
    "name": "phoneinfoga_osint",
    "description": (
        "Global International Phone OSINT Pro v2 supporting ALL 240+ countries and territories "
        "(+1, +44, +91, +971, +49, +33, +81, +61, +7, 00-prefixed IDD, etc.). Performs instant offline "
        "E.164 validation, carrier, location, live caller timezone, global VoIP/premium/Wangiri fraud checks, "
        "1,713 Indian prefixes + TRAI 140/160, 49+ country-adaptive PhoneInfoga footprinting dorks, batch scans, "
        "and live global API enrichment (OVH, Numverify, AbstractAPI, Veriphone, IPQualityScore, Twilio, Google CSE)."
    ),
    "brief": "Global 240+ country Phone OSINT Pro: validation, carrier, timezone, fraud/VoIP risk, dorks & live APIs.",
    "tier": "extra",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["scan", "quick", "dorks", "open_dorks", "batch_scan", "binary_scan", "stats"],
                "description": "scan (full global report), quick (offline instant), dorks/open_dorks (country-adaptive + global dorks), batch_scan (multiple numbers), binary_scan (optional phoneinfoga.exe), stats",
            },
            "phone_number": {"type": "STRING", "description": "Any international phone number (e.g. +14155552671, +447911123456, +971501234567, +919876543210, 004930123456)"},
            "phone_numbers": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "List of international numbers for action='batch_scan'",
            },
            "default_region": {"type": "STRING", "description": "Optional ISO-2 fallback region only if user omits '+' country code (e.g. US, GB, IN, AE, DE)"},
            "category": {
                "type": "STRING",
                "enum": ["country_reputation", "reputation", "disposable_providers", "general", "social_media", "individuals"],
                "description": "Dork category for action='dorks' or 'open_dorks'",
            },
            "open_browser": {"type": "BOOLEAN", "description": "Open top dork URLs in browser (default false)"},
            "limit": {"type": "INTEGER", "description": "Max dork tabs to open (1-6, default 3)"},
        },
        "required": ["action"],
    },
}

TOOL = {**_SCHEMA, "handler": handler}
PLUGIN = dict(_SCHEMA)
