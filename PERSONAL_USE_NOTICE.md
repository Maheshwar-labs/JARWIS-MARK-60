# PERSONAL BUILD - DO NOT UPLOAD OR SHARE

This folder is **Jarvis Mark 60 - Personal Edition**. It contains code taken from
**Brahma-Ai-Evo** (Copyright (c) 2024-2026 TiTech Prabha Solutions / Suryaansh Tiwari),
which is licensed under a *Source-Available Personal Use License (Strict Non-Distribution)*.

That license allows running and modifying the code on your own computer for private,
non-commercial use. It forbids sharing it, publishing it, uploading it to GitHub or any
other host, and commercial use. So this build is for **your own machine only**.

Public/GitHub-safe build: `Jarvis-Mark-60-Maheshwar-Edition` (it has none of the files below,
but see PROVENANCE_REPORT.md about the base code).

## Brahma-Ai-Evo material in this build (renamed to Jarvis naming)
- `agent/` - planner, executor, error_handler, task_queue
- `skills/` - api-mock-engine, browser-automation, code-review, database-architect, docker-devops,
  fullstack-scaffolder, git-workflow, github-automation, performance-profiler, security-auditor,
  test-driven-development, web-scraper-stealth
- `features/` - ascii_banner, circuit_schematic, flights_specific_area, shopping_agent,
  system_monitor_ascii, show_gif, show_headphones_image, make_stickman_dance_when
- `jarvis-connect-android/` - Android companion app source (unfinished scaffold)
- `installer/`, `sound_manager.py`, `workspace_store.py`, `plugin_manager.py` - present but
  not wired into the app (they need UI / startup hooks)
- Plus the large overlap with the Brahma code base already inside the Jarvis base (see PROVENANCE_REPORT.md).

Mark 60's own additions (run trace, power profile, usage report, six `*-m60`/original skills,
CI gate, tests) are original work.
