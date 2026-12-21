========================================================================
  JARVIS MARK 60 -- ADVANCED MULTI-DIVISION AGENT PACK v2 (LAZY-LOAD)
========================================================================

INCLUDED (82 FILES):
  - 72 Verbatim Specialist Agents across 10 Divisions:
      * agents/academic/            (6)
      * agents/design/             (10)
      * agents/engineering/        (10)
      * agents/finance/             (5)
      * agents/marketing/          (10)
      * agents/paid-media/          (7)
      * agents/product/             (6)
      * agents/project-management/  (7)
      * agents/research/            (1)
      * agents/security/           (10)
  - 6 Multi-Agent Workflow Blueprints in agents/_workflows/ (verbatim)
  - Upgraded core/tasks/agents.py (v2):
      * Header-only startup scan (~15 ms, 0 bodies in RAM at idle)
      * True zero-disk repr(), ==, copy(), deepcopy(), pickle, catalog(), search()
      * Bounded thread-safe LRU cache (max 8 bodies; JARVIS_AGENT_CACHE_MAX)
      * Context-managed os.scandir() (no Windows handle leaks)
      * Full YAML list tools: and folded/literal multiline header support
      * Graceful fallback if an agent .md file is deleted/moved at runtime
      * Pure ASCII console/error strings (zero Windows CP437/CP1252 crashes)
      * Preserves existing agents/general.md & agents/researcher.md untouched
  - tests/verify_agents_pack.py (Full integrity, lazy-load & wiring test)
  - agents/MANIFEST.json (SHA-256 checksums for all 78 verbatim files)

BULLETPROOF ONE-COMMAND INSTALL & VERIFY (inside Jarvis-Mark-60-PERSONAL CMD):
  (if not exist backups mkdir backups) && copy /y core\tasks\agents.py backups\agents.py.bak >nul & tar -xf "C:\Users\JAI SHREE KRISHNA\Downloads\Jarvis_Mark60_Agents_Pack_v2.zip" && python tests\verify_agents_pack.py

OPTIONAL LOW-RAM TUNING:
  set JARVIS_AGENT_CACHE_MAX=4
========================================================================
