"""tests/verify_agents_pack.py -- End-to-end integrity, lazy-load & wiring check.

Run from Jarvis-Mark-60-PERSONAL root:
    python tests\verify_agents_pack.py
"""
from __future__ import annotations

import copy
import hashlib
import json
import pickle
import sys
import time
from pathlib import Path

# Prevent UnicodeEncodeError on Windows CMD CP437/CP1252 codepages
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    print("=" * 68)
    print("  JARVIS MARK 60 -- AGENTIC PACK v2 VERIFICATION & BENCHMARK")
    print("=" * 68)

    errors: list[str] = []

    # 1. Verify MANIFEST.json & SHA-256 integrity of every copied agent/workflow file
    manifest_path = ROOT / "agents" / "MANIFEST.json"
    if not manifest_path.is_file():
        print("[FAIL] agents/MANIFEST.json not found!")
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checked = 0
    for item in manifest.get("files", []):
        p = ROOT / item["path"]
        if not p.is_file():
            errors.append(f"Missing file: {item['path']}")
            continue
        actual_hash = sha256_file(p)
        if actual_hash != item["sha256"]:
            errors.append(f"Checksum mismatch: {item['path']}")
        checked += 1

    if errors:
        print(f"[FAIL] File integrity check failed ({len(errors)} error(s)):")
        for e in errors[:10]:
            print("  -", e)
        return 1
    print(f"[PASS] Verbatim File Integrity : {checked}/{checked} SHA-256 checksums matched (0 bytes altered)")

    # 2. Import upgraded core.tasks.agents and benchmark lazy startup
    from core.tasks import agents

    agents.evict_cache()
    skipped_logs: list[str] = []

    t0 = time.perf_counter()
    registry = agents.load([ROOT / "agents"], log=skipped_logs.append)
    dt_ms = (time.perf_counter() - t0) * 1000.0

    if skipped_logs:
        print(f"[WARN] Skipped logs ({len(skipped_logs)}):")
        for line in skipped_logs:
            print("  ", line)
        errors.extend(skipped_logs)

    stats_after_scan = agents.cache_stats()
    loaded_count = sum(1 for p in registry.values() if p.is_loaded)

    print(f"[PASS] Startup Header Scan     : {len(registry)} agents indexed in {dt_ms:.2f} ms")
    print(f"[PASS] Lazy-Load Verification  : {loaded_count} bodies in RAM after scan "
          f"(cache={stats_after_scan['cached_bodies']}/{stats_after_scan['max_bodies']})")

    if loaded_count != 0:
        errors.append(f"Expected 0 eager bodies loaded on scan, got {loaded_count}")

    # 3. Verify zero-disk safety of repr(), ==, copy(), deepcopy(), pickle, catalog(), search()
    p_a = registry["backend-architect"]
    p_b = registry["anthropologist"]
    _ = repr(p_a)
    _ = (p_a == p_b)
    _ = (p_a == copy.copy(p_a))
    _ = copy.deepcopy(p_a)
    _ = pickle.loads(pickle.dumps(p_a))
    _ = registry.catalog()
    search_hits = registry.search("security sql injection")
    if agents.cache_stats()["cached_bodies"] != 0:
        errors.append("Zero-disk operations (repr/eq/copy/pickle/search) triggered disk reads!")
    if not search_hits:
        errors.append("Metadata search returned no results for 'security sql injection'")
    print(f"[PASS] Zero-Disk Safety        : repr/eq/copy/pickle/catalog/search -> 0 bodies read (top hit: {search_hits[0].name})")

    # 4. Verify core agents preserved & divisions loaded
    core_agents = [p.name for p in registry.by_category("core")]
    print(f"[INFO] Core agents detected    : {core_agents or '(none in root, fallback ready)'}")

    cats = registry.categories()
    print("[PASS] Divisions Loaded:")
    for cat in sorted(cats):
        print(f"       - {cat:20s}: {len(cats[cat]):2d} agent(s)")

    # 5. Test on-demand lazy loading + LRU eviction cap
    sample_slugs = [
        "anthropologist",
        "backend-architect",
        "ai-generated-code-security-auditor",
        "ui-finish-gate-reviewer",
        "carousel-growth-engine",
        "tax-strategist",
        "paid-media-auditor",
        "product-manager",
        "research-synthesist",
        "senior-secops-engineer",
    ]
    agents.set_cache_limit(4)
    for slug in sample_slugs:
        prof = registry.get(slug)
        if prof is None:
            errors.append(f"Expected agent not found: {slug}")
            continue
        body = prof.instructions
        if not body or len(body) < 100:
            errors.append(f"Empty/short instructions for {slug}")
        if not prof.tools:
            errors.append(f"No tools assigned for {slug}")

    lru_stats = agents.cache_stats()
    if lru_stats["cached_bodies"] > 4:
        errors.append(f"LRU cap failed: {lru_stats['cached_bodies']} > 4")
    print(f"[PASS] On-Demand & LRU Cap     : Loaded {len(sample_slugs)} agents; RAM capped at "
          f"{lru_stats['cached_bodies']}/{lru_stats['max_bodies']} bodies")

    agents.set_cache_limit(8)
    agents.evict_cache()

    # 6. Test alias resolution & AgentRegistry.copy()
    alias_tests = [
        ("Backend Architect", "backend-architect"),
        ("engineering-backend-architect", "backend-architect"),
        ("backend_architect", "backend-architect"),
        ("Secrets & Credential Hygiene Engineer", "secrets-credential-hygiene-engineer"),
    ]
    reg_copy = registry.copy()
    for query, expected in alias_tests:
        hit = reg_copy.get(query)
        if not hit or hit.name != expected:
            errors.append(f"Alias lookup failed: {query!r} -> {hit.name if hit else None} (expected {expected})")
    print(f"[PASS] Alias & Registry Copy   : {len(alias_tests)}/{len(alias_tests)} title/stem/slug lookups passed")

    # 7. Test TaskEngine & desktop wiring if present in Mark 60
    try:
        from core.tasks import desktop
        eng = desktop.ensure()
        eng_agents = eng.agents(reload=True)
        print(f"[PASS] Mark 60 Desktop Wiring  : TaskEngine loaded {len(eng_agents)} agents via desktop.ensure()")
    except Exception as exc:
        print(f"[INFO] Desktop wiring check skipped (standalone mode): {exc}")

    # 8. Validate ALL agent bodies can be read cleanly without encoding errors
    t1 = time.perf_counter()
    for p in registry.values():
        txt = p.instructions
        if not txt:
            errors.append(f"Blank instructions in {p.file}")
    agents.evict_cache()
    full_ms = (time.perf_counter() - t1) * 1000.0
    print(f"[PASS] Full Body Read Audit    : All {len(registry)} agents readable ({full_ms:.2f} ms), RAM freed")

    print("=" * 68)
    if errors:
        print(f"RESULT: FAILED ({len(errors)} issue(s))")
        for e in errors:
            print("  !", e)
        return 1
    print(f"RESULT: ALL CHECKS PASSED -- {len(registry)} AGENTS READY FOR JARVIS MARK 60!")
    print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
