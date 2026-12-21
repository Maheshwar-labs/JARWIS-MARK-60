"""
plugins/yara_scanner.py — Defensive YARA Malware & Malicious Document Scanner.

Architecture guarantees (Mark-58/59 compliant):
  - ZERO boot-time overhead: stdlib-only imports at module load. `yara-python`
    and `plyer` are never imported until a scan is requested.
  - Isolated Subprocess Worker (28s hard timeout): runs compilation and scanning
    in a child Python process so RAM is 100% released back to Windows after each scan.
  - Compiled Binary `.yarc` Cache (`data/yara_cache/`): compiles a profile once
    and reloads in milliseconds on future scans.
  - Self-Healing Compiler: if any individual rule fails on a given yara-python
    build, automatically falls back to per-file compilation skipping only the
    incompatible file instead of crashing.
  - Dual Loader Compatibility: exports BOTH `TOOL` + `handler()` (returns
    structured dict + 2-sentence spoken summary) AND `PLUGIN` + `run()`.
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any


def _project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _rules_dir() -> Path:
    return _project_root() / "data" / "yara_rules"


def _cache_dir() -> Path:
    return _project_root() / "data" / "yara_cache"


def _desktop_notify(title: str, message: str) -> None:
    try:
        from plyer import notification  # type: ignore

        notification.notify(
            title=str(title)[:64],
            message=str(message)[:240],
            app_name="JARVIS YARA Shield",
            timeout=7,
        )
    except Exception:
        pass


def _make_result(
    status: str,
    data: dict[str, Any],
    spoken_summary: str,
    *,
    player=None,
    panel_title: str = "",
) -> dict[str, Any]:
    clean = " ".join(str(spoken_summary or "").split())
    out = {
        "plugin": "yara_scanner",
        "status": status,
        "data": data,
        "spoken_summary": clean,
    }
    if player is not None:
        try:
            if hasattr(player, "show_content") and panel_title:
                player.show_content(panel_title, json.dumps(data, indent=2, ensure_ascii=False)[:12000])
        except Exception:
            pass
        try:
            if hasattr(player, "write_log"):
                player.write_log(f"JARVIS: {clean}")
        except Exception:
            pass
    return out


_YARA_WORKER = r"""
import hashlib, json, pathlib, re, sys, time

payload = json.loads(sys.stdin.read())
mode = payload["mode"]
rules_dir = pathlib.Path(payload["rules_dir"])
cache_dir = pathlib.Path(payload["cache_dir"])
profile = payload.get("profile", "quick")
max_mb = float(payload.get("max_mb", 35.0))
max_files = int(payload.get("max_files", 40))

try:
    import yara
except ImportError:
    print(json.dumps({
        "ok": False,
        "error": "yara-python is not installed. Run: pip install yara-python"
    }))
    sys.exit(0)

profile_file = rules_dir / f"profile_{profile}.yar"
if not profile_file.is_file():
    print(json.dumps({"ok": False, "error": f"YARA profile not found: {profile_file}"}))
    sys.exit(0)

cache_dir.mkdir(parents=True, exist_ok=True)
yarc_path = cache_dir / f"profile_{profile}.yarc"

def _compile_or_load():
    t0 = time.monotonic()
    if yarc_path.is_file() and yarc_path.stat().st_mtime >= profile_file.stat().st_mtime:
        try:
            return yara.load(str(yarc_path)), round((time.monotonic() - t0) * 1000), True, 0
        except Exception:
            pass
    skipped = 0
    try:
        rules = yara.compile(filepath=str(profile_file))
    except Exception:
        # Self-healing fallback: validate each included file individually and skip only broken ones
        includes = re.findall(r'include\s+"\./([^"]+)"', profile_file.read_text(encoding="utf-8", errors="ignore"))
        valid_map = {}
        for idx, rel in enumerate(includes):
            fp = rules_dir / rel
            if not fp.is_file():
                skipped += 1
                continue
            try:
                yara.compile(filepath=str(fp))
                valid_map[f"r{idx}"] = str(fp)
            except Exception:
                skipped += 1
        if not valid_map:
            raise RuntimeError("No YARA rules could be compiled in this profile.")
        rules = yara.compile(filepaths=valid_map)
    try:
        rules.save(str(yarc_path))
    except Exception:
        pass
    return rules, round((time.monotonic() - t0) * 1000), False, skipped

def _sha256(fp: pathlib.Path) -> str:
    h = hashlib.sha256()
    with fp.open("rb") as fh:
        for chunk in iter(lambda: fh.read(131072), b""):
            h.update(chunk)
    return h.hexdigest()

def _scan_one(rules, fp: pathlib.Path) -> dict:
    sz = fp.stat().st_size
    if sz > int(max_mb * 1024 * 1024):
        return {"file": str(fp), "skipped": True, "reason": f"Exceeds {max_mb} MB limit ({round(sz / 1048576, 1)} MB)"}
    matches = rules.match(str(fp), timeout=12)
    hits = []
    for m in matches[:25]:
        hits.append({
            "rule": m.rule,
            "tags": list(m.tags or []),
            "description": str((m.meta or {}).get("description", ""))[:180],
        })
    return {
        "file": str(fp),
        "name": fp.name,
        "size_bytes": sz,
        "sha256": _sha256(fp),
        "verdict": "THREAT_DETECTED" if hits else "CLEAN",
        "match_count": len(matches),
        "matches": hits,
    }

try:
    rules, load_ms, from_cache, skipped_rules = _compile_or_load()
    if mode == "build_cache":
        print(json.dumps({
            "ok": True,
            "profile": profile,
            "cache_file": str(yarc_path),
            "cache_kb": round(yarc_path.stat().st_size / 1024.0, 1) if yarc_path.is_file() else 0,
            "load_ms": load_ms,
            "from_cache": from_cache,
            "skipped_rules": skipped_rules,
        }, ensure_ascii=False))
        sys.exit(0)

    target = pathlib.Path(payload["target"]).expanduser()
    if mode == "scan_file":
        if not target.is_file():
            print(json.dumps({"ok": False, "error": f"File not found: {target}"}))
            sys.exit(0)
        res = _scan_one(rules, target)
        res.update({"profile": profile, "load_ms": load_ms, "from_cache": from_cache, "skipped_rules": skipped_rules})
        print(json.dumps({"ok": True, "result": res}, ensure_ascii=False))
        sys.exit(0)

    if mode == "scan_folder":
        if not target.is_dir():
            print(json.dumps({"ok": False, "error": f"Folder not found: {target}"}))
            sys.exit(0)
        files = sorted(
            (p for p in target.iterdir() if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:max_files]
        scanned = []
        flagged = []
        for fp in files:
            r = _scan_one(rules, fp)
            scanned.append(r)
            if r.get("verdict") == "THREAT_DETECTED":
                flagged.append(r)
        print(json.dumps({
            "ok": True,
            "result": {
                "folder": str(target),
                "profile": profile,
                "files_scanned": len(scanned),
                "threats_found": len(flagged),
                "flagged_files": flagged[:15],
                "load_ms": load_ms,
                "from_cache": from_cache,
            },
        }, ensure_ascii=False))
        sys.exit(0)

    print(json.dumps({"ok": False, "error": f"Unknown worker mode: {mode}"}))
except Exception as exc:
    print(json.dumps({"ok": False, "error": str(exc)[:240]}))
"""


def _run_worker(payload: dict[str, Any], timeout_s: int = 28) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "input": json.dumps(payload, ensure_ascii=False),
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": max(8, min(60, int(timeout_s))),
    }
    if platform.system() == "Windows":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run([sys.executable, "-c", _YARA_WORKER], **kwargs)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"YARA scan timed out after {timeout_s}s. Try profile='quick' or 'maldocs'."}
    except Exception as exc:
        return {"ok": False, "error": f"Worker launch error: {exc}"}

    for ln in reversed([x.strip() for x in (proc.stdout or "").splitlines() if x.strip()]):
        if ln.startswith("{") and ln.endswith("}"):
            try:
                return json.loads(ln)
            except json.JSONDecodeError:
                pass
    tail = ((proc.stderr or proc.stdout or "").strip().splitlines() or ["Empty worker output"])[-1]
    return {"ok": False, "error": f"Worker exited with code {proc.returncode}: {tail[:200]}"}


def _load_meta() -> dict[str, Any]:
    mp = _rules_dir() / "catalog_meta.json"
    if mp.is_file():
        try:
            return json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"total_files": 0, "total_rules": 0, "profiles": {}, "categories": {}}


def handler(parameters: dict, player=None, session_memory=None) -> dict:
    p = dict(parameters or {})
    action = str(p.get("action") or "stats").strip().lower()
    profile = str(p.get("profile") or "quick").strip().lower()
    if profile not in ("quick", "maldocs", "email", "malware", "full"):
        profile = "quick"

    rdir = _rules_dir()
    cdir = _cache_dir()

    if action in ("stats", "profiles"):
        meta = _load_meta()
        cached = sorted(f.stem.replace("profile_", "") for f in cdir.glob("profile_*.yarc")) if cdir.is_dir() else []
        meta["cached_profiles"] = cached
        spoken = (
            f"YARA Shield has {meta.get('total_rules', 0)} sanitized defensive rules across "
            f"{meta.get('total_files', 0)} files in {len(meta.get('categories', {}))} categories. "
            f"Available scan profiles are quick, maldocs, email, malware, and full."
        )
        return _make_result("ok", meta, spoken, player=player, panel_title="YARA Shield — Rules & Profiles")

    if action == "build_cache":
        res = _run_worker(
            {"mode": "build_cache", "rules_dir": str(rdir), "cache_dir": str(cdir), "profile": profile},
            timeout_s=45,
        )
        if not res.get("ok"):
            return _make_result("error", res, f"YARA cache build failed: {res.get('error')}.", player=player)
        spoken = (
            f"Compiled and cached the {profile} YARA profile in {res['load_ms']} milliseconds. "
            f"Future scans with this profile will now load almost instantly."
        )
        return _make_result("ok", res, spoken, player=player, panel_title=f"YARA Cache Ready: {profile}")

    if action == "scan_file":
        target = str(p.get("file_path") or p.get("path") or "").strip()
        if not target:
            return _make_result(
                "error",
                {"error": "Missing file_path parameter."},
                "Please provide the local file path you want me to scan with YARA Shield.",
                player=player,
            )
        res = _run_worker(
            {
                "mode": "scan_file",
                "rules_dir": str(rdir),
                "cache_dir": str(cdir),
                "profile": profile,
                "target": target,
            },
            timeout_s=28,
        )
        if not res.get("ok"):
            return _make_result("error", res, f"YARA scan could not complete: {res.get('error')}.", player=player)
        info = res["result"]
        if info.get("skipped"):
            return _make_result("ok", info, f"Skipped scanning {Path(target).name}: {info.get('reason')}.", player=player)
        if info["verdict"] == "THREAT_DETECTED":
            top_rules = ", ".join(m["rule"] for m in info["matches"][:3])
            _desktop_notify("JARVIS YARA Shield — THREAT DETECTED", f"{info['name']}: {top_rules}")
            spoken = (
                f"Security alert: YARA Shield flagged {info['name']} with {info['match_count']} signature matches "
                f"including {top_rules}. Do not open or execute this file."
            )
        else:
            spoken = (
                f"YARA Shield scanned {info['name']} using the {profile} profile and found zero threat signatures. "
                f"The file appears clean against our local ruleset."
            )
        return _make_result(
            "ok",
            info,
            spoken,
            player=player,
            panel_title=f"YARA Scan: {info['name']} ({info['verdict']})",
        )

    if action == "scan_folder":
        folder = str(p.get("folder_path") or p.get("path") or str(Path.home() / "Downloads")).strip()
        max_files = max(1, min(60, int(p.get("max_files") or 25)))
        res = _run_worker(
            {
                "mode": "scan_folder",
                "rules_dir": str(rdir),
                "cache_dir": str(cdir),
                "profile": profile,
                "target": folder,
                "max_files": max_files,
            },
            timeout_s=30,
        )
        if not res.get("ok"):
            return _make_result("error", res, f"YARA folder scan failed: {res.get('error')}.", player=player)
        info = res["result"]
        if info["threats_found"] > 0:
            names = ", ".join(f["name"] for f in info["flagged_files"][:3])
            _desktop_notify("JARVIS YARA Shield — Folder Alert", f"{info['threats_found']} flagged: {names}")
            spoken = (
                f"Warning: scanned {info['files_scanned']} recent files and flagged {info['threats_found']} suspicious "
                f"items including {names}. Review the security panel before opening them."
            )
        else:
            spoken = (
                f"Scanned {info['files_scanned']} recent files in {Path(folder).name} using the {profile} profile. "
                f"No YARA threat signatures were detected."
            )
        return _make_result(
            "ok",
            info,
            spoken,
            player=player,
            panel_title=f"YARA Folder Scan ({info['threats_found']} flagged)",
        )

    return _make_result(
        "error",
        {"error": f"Unknown action '{action}'"},
        "Use scan_file, scan_folder, build_cache, or profiles with YARA Shield.",
        player=player,
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    res = handler(parameters, player=player, session_memory=session_memory)
    return str(res.get("spoken_summary") or "Done.")


_SCHEMA = {
    "name": "yara_scanner",
    "description": (
        "Offline defensive YARA malware and malicious document scanner with 12,800+ sanitized rules "
        "(maldocs, phishing emails, CVEs, packers, webshells, malware). Scans local files or folders "
        "inside an isolated low-RAM subprocess with compiled .yarc caching and desktop threat alerts."
    ),
    "brief": "Scans local files or folders offline using 12,800+ sanitized YARA threat rules.",
    "tier": "extra",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["scan_file", "scan_folder", "build_cache", "profiles", "stats"]},
            "file_path": {"type": "STRING", "description": "Local file path for action='scan_file'"},
            "folder_path": {"type": "STRING", "description": "Folder path for action='scan_folder' (defaults to Downloads)"},
            "profile": {
                "type": "STRING",
                "enum": ["quick", "maldocs", "email", "malware", "full"],
                "description": "Rule profile: quick (74 fast rules, default), maldocs (PDF/Office), email, malware, or full (all 480 files)",
            },
            "max_files": {"type": "INTEGER", "description": "Max recent files to scan in scan_folder (default 25)"},
        },
        "required": ["action"],
    },
}

TOOL = {**_SCHEMA, "handler": handler}
PLUGIN = dict(_SCHEMA)
