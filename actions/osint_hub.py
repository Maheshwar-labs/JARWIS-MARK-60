"""
actions/osint_hub.py — Advanced Autonomous OSINT & Reconnaissance Tool for JARVIS.

Exposes the complete 1,400-tool Awesome OSINT catalog (76 categories, zero removals)
PLUS live passive domain/IP/username/email recon, Google/Shodan/Censys dork generation,
IOC extraction, browser pivot launching, and SQLite WAL OSINT case dossiers.
"""
from __future__ import annotations

import json
from core import osint_engine, outcome


def _show_panel(player, title: str, text: str) -> None:
    try:
        if player is not None and hasattr(player, "show_content"):
            player.show_content(title, text)
    except Exception:
        pass


def osint_hub(parameters: dict | None = None, player=None, **kwargs) -> str:
    p = dict(parameters or {})
    action = str(p.get("action") or "search").strip().lower()
    target = str(p.get("target") or p.get("query") or "").strip()
    case_id = str(p.get("case_id") or "").strip()
    eng = osint_engine.get()

    if action == "stats":
        return outcome.done("osint_hub", **eng.stats())

    if action == "categories":
        cats = eng.list_categories()
        lines = [f"- {c['category']} ({c['count']})" for c in cats]
        panel_txt = "\n".join(lines)
        _show_panel(player, f"OSINT Catalog — {len(cats)} Categories (1,400 Tools)", panel_txt)
        return outcome.done("osint_hub", count=len(cats), categories=panel_txt)

    if action == "category_items":
        cat = str(p.get("category") or target).strip()
        if not cat:
            return outcome.failed("osint_hub", "specify 'category' name")
        items = eng.category_items(cat, limit=int(p.get("limit") or 60))
        lines = [f"- {it['name']} ({it['url']}): {it['desc']}" for it in items]
        panel_txt = "\n".join(lines) or "No tools in that category."
        _show_panel(player, f"OSINT Category: {cat} ({len(items)} tools)", panel_txt)
        return outcome.done("osint_hub", category=cat, count=len(items), tools=panel_txt[:6000])

    if action == "search":
        category = str(p.get("category") or "").strip()
        limit = int(p.get("limit") or 20)
        hits = eng.search_tools(target, category=category, limit=limit)
        lines = [f"- [{h['category']}] {h['name']} ({h['url']}): {h['desc']}" for h in hits]
        panel_txt = "\n".join(lines) or "No matching OSINT tools found."
        if hits:
            _show_panel(player, f"OSINT Search: {target or category} ({len(hits)} hits)", panel_txt)
        return outcome.done("osint_hub", query=target, matches=len(hits), results=panel_txt[:6000])

    if action == "open_tool":
        ok, msg = eng.open_tool(target)
        return outcome.done("osint_hub", note=msg) if ok else outcome.failed("osint_hub", msg)

    if action == "recon_domain":
        if not target:
            return outcome.failed("osint_hub", "specify 'target' domain (e.g. example.com)")
        res = eng.recon_domain(target, include_ct=bool(p.get("include_ct", True)))
        if "error" in res:
            return outcome.failed("osint_hub", res["error"])
        if case_id:
            eng.case_add_finding(case_id, "recon_domain", res)
        pretty = json.dumps(res, indent=2, ensure_ascii=False)
        _show_panel(player, f"Domain OSINT: {res['domain']}", pretty[:12000])
        return outcome.done(
            "osint_hub",
            domain=res["domain"],
            a_records=", ".join(res.get("dns", {}).get("A", [])[:5]),
            registrar=res.get("rdap", {}).get("registrar", ""),
            subdomains_found=len(res.get("ct_subdomains", [])),
            details=pretty[:5500],
        )

    if action == "recon_ip":
        if not target:
            return outcome.failed("osint_hub", "specify 'target' IP address")
        res = eng.recon_ip(target)
        if "error" in res:
            return outcome.failed("osint_hub", res["error"])
        if case_id:
            eng.case_add_finding(case_id, "recon_ip", res)
        pretty = json.dumps(res, indent=2, ensure_ascii=False)
        _show_panel(player, f"IP OSINT: {res['ip']}", pretty[:12000])
        return outcome.done("osint_hub", ip=res["ip"], reverse_dns=res.get("reverse_dns", ""), details=pretty[:5500])

    if action == "recon_username":
        if not target:
            return outcome.failed("osint_hub", "specify 'target' username")
        res = eng.recon_username(target)
        if "error" in res:
            return outcome.failed("osint_hub", res["error"])
        if case_id:
            eng.case_add_finding(case_id, "recon_username", res)
        found_lines = [f"- {x['platform']}: {x['url']}" for x in res.get("profiles_found", [])]
        piv_lines = [f"- {x['tool']}: {x['url']}" for x in res.get("pivots", [])]
        panel_txt = "PROFILES FOUND:\n" + ("\n".join(found_lines) or "None on quick probe") + "\n\nDEEP OSINT PIVOTS:\n" + "\n".join(piv_lines)
        _show_panel(player, f"Username OSINT: @{res['username']} ({res['found_count']}/{res['platforms_checked']})", panel_txt)
        return outcome.done(
            "osint_hub",
            username=res["username"],
            checked=res["platforms_checked"],
            found_count=res["found_count"],
            profiles="\n".join(found_lines) or "none",
            pivots="\n".join(piv_lines),
        )

    if action == "recon_email":
        if not target:
            return outcome.failed("osint_hub", "specify 'target' email address")
        res = eng.recon_email(target)
        if "error" in res:
            return outcome.failed("osint_hub", res["error"])
        if case_id:
            eng.case_add_finding(case_id, "recon_email", res)
        pretty = json.dumps(res, indent=2, ensure_ascii=False)
        _show_panel(player, f"Email OSINT: {res['email']}", pretty[:12000])
        return outcome.done("osint_hub", email=res["email"], details=pretty[:5500])

    if action == "build_dorks":
        if not target:
            return outcome.failed("osint_hub", "specify 'target' for dork generation")
        ttype = str(p.get("target_type") or "domain")
        res = eng.build_dorks(target, ttype)
        lines = [f"- {d['name']}\n  Query: {d['query']}\n  URL: {d['url']}" for d in res["dorks"]]
        panel_txt = "\n".join(lines)
        _show_panel(player, f"OSINT Dorks ({ttype}): {target}", panel_txt)
        return outcome.done("osint_hub", target=target, count=len(res["dorks"]), dorks=panel_txt[:5500])

    if action == "extract_iocs":
        res = eng.extract_iocs(text=str(p.get("text") or target), file_path=str(p.get("file_path") or ""))
        if "error" in res:
            return outcome.failed("osint_hub", res["error"])
        if case_id:
            eng.case_add_finding(case_id, "extract_iocs", res)
        pretty = json.dumps(res, indent=2, ensure_ascii=False)
        _show_panel(player, f"IOC Extraction ({res['total_iocs']} indicators)", pretty[:12000])
        return outcome.done("osint_hub", total_iocs=res["total_iocs"], details=pretty[:5500])

    if action == "open_pivots":
        if not target:
            return outcome.failed("osint_hub", "specify 'target' to open OSINT pivots for")
        ttype = str(p.get("target_type") or "domain")
        pivs = eng.open_pivots(target, ttype, limit=int(p.get("limit") or 5))
        return outcome.done("osint_hub", opened=len(pivs), tools=", ".join(x["tool"] for x in pivs))

    if action == "case_create":
        title = str(p.get("title") or f"Investigation: {target}").strip()
        if not target:
            return outcome.failed("osint_hub", "specify 'target' to create an OSINT case")
        c = eng.case_create(title, target, str(p.get("notes") or ""))
        return outcome.done("osint_hub", **c)

    if action == "case_add":
        if not case_id:
            return outcome.failed("osint_hub", "specify 'case_id'")
        ok = eng.case_add_finding(case_id, str(p.get("kind") or "note"), p.get("notes") or target)
        return outcome.done("osint_hub", case_id=case_id, saved=ok) if ok else outcome.failed("osint_hub", f"case '{case_id}' not found")

    if action == "case_list":
        cases = eng.case_list()
        lines = [f"- [{c['case_id']}] {c['title']} | target={c['target']} | findings={c['findings']} ({c['updated']})" for c in cases]
        return outcome.done("osint_hub", count=len(cases), cases="\n".join(lines) or "no OSINT cases yet")

    if action == "case_export":
        if not case_id:
            return outcome.failed("osint_hub", "specify 'case_id' to export")
        ok, path_str, md = eng.case_export(case_id)
        if not ok:
            return outcome.failed("osint_hub", md)
        _show_panel(player, f"OSINT Dossier: {case_id}", md[:12000])
        return outcome.done("osint_hub", case_id=case_id, file=path_str, length=len(md))

    return outcome.failed(
        "osint_hub",
        f"unknown action '{action}'. Use: search | categories | category_items | open_tool | "
        "recon_domain | recon_ip | recon_username | recon_email | build_dorks | extract_iocs | "
        "open_pivots | case_create | case_add | case_list | case_export | stats",
    )


TOOL = {
    "name": "osint_hub",
    "description": (
        "Complete Advanced OSINT & Threat Intelligence Suite with ALL 1,400 curated Awesome OSINT "
        "tools/bots/engines across 76 categories (zero removals) PLUS live passive reconnaissance: "
        "- Catalog: action='search' (query, category), 'categories', 'category_items', 'open_tool', 'stats'. "
        "- Live Recon: action='recon_domain' (DoH DNS/SPF/DMARC, RDAP WHOIS, live SSL/SANs, crt.sh subdomains, HTTP headers), "
        "'recon_ip' (rDNS, Geo/ASN, RDAP), 'recon_username' (24-platform live scan), 'recon_email' (MX/SPF/DMARC, Gravatar, GitHub). "
        "- Power Tools: action='build_dorks' (Google/Shodan/Censys/FOFA/GitHub dorks), 'extract_iocs' (IPs/domains/hashes/CVEs/wallets), "
        "'open_pivots' (opens top OSINT tools in browser pre-filled with target). "
        "- Cases: action='case_create', 'case_add', 'case_list', 'case_export' (exports Markdown dossier + shows on HUD panel)."
    ),
    "brief": "Full 1,400-tool OSINT catalog + live domain/IP/username/email recon, dorks, IOCs & dossiers.",
    "tier": "core",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": [
                    "search", "categories", "category_items", "open_tool", "stats",
                    "recon_domain", "recon_ip", "recon_username", "recon_email",
                    "build_dorks", "extract_iocs", "open_pivots",
                    "case_create", "case_add", "case_list", "case_export",
                ],
            },
            "target": {"type": "STRING", "description": "Domain, IP, username, email, keyword, or tool name/URL"},
            "query": {"type": "STRING", "description": "Search keyword for action='search'"},
            "category": {"type": "STRING", "description": "Category name/filter (e.g. Telegram / Telegram Bots, Threat Intelligence, DNS)"},
            "target_type": {"type": "STRING", "enum": ["domain", "ip", "username", "email", "hash", "keyword"]},
            "text": {"type": "STRING", "description": "Raw text for extract_iocs"},
            "file_path": {"type": "STRING", "description": "Local file path for extract_iocs"},
            "case_id": {"type": "STRING", "description": "Optional OSINT case ID to auto-save recon findings or export dossier"},
            "title": {"type": "STRING", "description": "Case title for case_create"},
            "notes": {"type": "STRING", "description": "Case notes or finding details"},
            "kind": {"type": "STRING", "description": "Finding label for case_add"},
            "limit": {"type": "INTEGER", "description": "Result/pivot count limit"},
            "include_ct": {"type": "BOOLEAN", "description": "Include crt.sh Certificate Transparency subdomains in recon_domain (default true)"},
        },
        "required": ["action"],
    },
    "handler": osint_hub,
}
