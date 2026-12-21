# ⚙️ J.A.R.V.I.S. MARK LX (60) — Maheshwar Edition

**The Real-Time Multimodal Voice, Vision, Liquid-Glass HUD & Autonomous 74-Agent Desktop Assistant — Created & Engineered by [Maheshwar](https://github.com/Maheshwar-labs)**

[![Creator: Maheshwar](https://img.shields.io/badge/Creator-Maheshwar-00d4ff?style=for-the-badge)](https://github.com/Maheshwar-labs)
[![Build: Mark LX (60)](https://img.shields.io/badge/Build-Mark%20LX%20%2860%29%20V8-ffb428?style=for-the-badge)](#-whats-new-in-mark-lx-60)
[![Python: 3.11–3.13](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-3776ab?style=for-the-badge)](#-requirements)
[![License: MIT](https://img.shields.io/badge/License-MIT-2ee6a6?style=for-the-badge)](#%EF%B8%8F-license)

A real-time multimodal voice AI that can **hear, see, speak, inspect any region of your screen, route long work across 74 specialist agents, and control your computer** — built on the **Gemini Live API** (`gemini-3.1-flash-live-preview`) with an 11-key rotating pool, multi-provider local/cloud fallback, and zero mandatory subscriptions. Tested and tuned to stay responsive even on **8 GB RAM / CPU-only laptops (Intel Core i3, no dedicated GPU)**.

---

## ✨ Overview

Earlier Marks built the voice session, local stack, background tasks, routines, and living HUD. **Mark LX (60) — Maheshwar Edition** turns that foundation into a complete, self-diagnosing desktop operating layer:

* **It sees what you circle, over any app.** The **V8 Floating Screen Lens** hovers cleanly over Chrome, VS Code, PDFs, and Desktop. Hold **Right Shift + drag** to circle any error, diagram, equation, or UI element — ask questions, generate interactive quizzes, render live diagrams/3D models, or receive step-by-step on-screen click guidance without switching windows.
* **It routes long tasks to the right specialist — out of 74.** Dropping 74 Markdown agent profiles into `agents/` used to leave 72 of them invisible to Gemini and silently drop to `general`. A new **Hybrid BM25F + Optional FastEmbed RRF Router** matches every task in **under 1 millisecond** with multi-term evidence gating, fuzzy slug recovery, recursive subfolder discovery, and safe sandboxed tool normalization.
* **It has a new Liquid-Glass HUD and the ORACLE hologram face.** A 5.4-second holographic iris boot sequence opens into frosted rounded glass panels, bundled `Outfit` typography, and the custom **ORACLE** additive holographic bust — pulsing golden core flares, voice-beat shockwaves, neural circuit energy packets, and cyan orbital comets drawn purely in software at high FPS with an automatic CPU quality governor.
* **It keeps your API pool alive and your daily plugins actually working.** Web search runs fast **DuckDuckGo (`ddgs`) first** behind a repaired 15-minute Gemini grounding circuit breaker so a single free-tier `429` never exhausts a rotating key pool. WhatsApp Desktop UI Automation now skips `0×0` helper windows and auto-restores minimized windows, while WhatsApp Web auto-discovers Chrome, Edge, Brave, and Vivaldi directly on Windows.
* **It measures itself, scales down for low RAM, and blocks bad commits.** Every plugin call is timed silently in `core/trace_log.py`, `power_profile` toggles heavy camera/3D plugins in one voice command (`lite` / `full`), and `tools/ci_check.py` gates syntax, local imports, plugin contracts, and secret leaks on every push.

---

## 🆕 What's New in Mark LX (60)

### 🔍 V8 Floating Screen Lens (`plugins/screen_lens.py`)

A desktop assistant should not force you to Alt-Tab back to its main window every time you want help with something on your screen. The V8 Screen Lens runs as a lightweight, always-on-top translucent overlay across your entire desktop:

* **Circle-to-Ask anywhere:** Hold **Right Shift** and drag a loop around a traceback in VS Code, a math problem in a PDF, a chart in Chrome, or a settings panel. Release to capture only that region and route it straight to JARVIS; press **Esc** to clear immediately.
* **Built-in interactive modes:** Ask a question about the circled area, generate a quick practice quiz from visible notes, sketch live visual explanations/diagrams, or get guided click-by-click instructions right on screen.
* **Zero main-window lock-in:** Works seamlessly alongside the full HUD, never steals focus from the app you are working in, and uses zero dedicated GPU shaders.

---

### ✨ Liquid-Glass HUD, Cinematic Boot & The ORACLE Face

Mark LX upgrades the visual layer (`gui/`) while keeping **every existing Mark 58/59 centrepiece intact** and adding full software-rendered animation tuned for CPU-only machines:

| Component | What Changed | Why It Stays Fast Without a GPU |
| :--- | :--- | :--- |
| **ORACLE Hologram (`gui/oracle.py`)** | High-resolution cyan-gold holographic bust (`gui/assets/oracle_face.jpg`) composited additively (`CompositionMode_Plus`) so pure black melts seamlessly into the HUD backdrop. Locked to the image's exact golden core `(510, 369)`: voice-reactive starburst flare, expanding shockwave ripples, horizontal/vertical lens crosshairs, golden neural circuit pulses along neck & chest, cyan orbital comets, scanline sweep, and floating levitation bob. | Image is scaled **once** per window size and blitted 1:1. A lightweight 110 px bloom copy swells with voice amplitude. An adaptive quality governor measures frame EMA every 30 frames and trims particles automatically if a frame exceeds 22 ms. |
| **9 Live Centrepieces (`LOOK → CENTRE`)** | All faces live together in a clean 3×3 picker grid with live labels in the dock & activity log: **`ORACLE`**, **`REAL`** (photo hologram), **`SUN`**, **`VFX`** (Nova), **`ARC CORE`**, **`REACTOR`**, **`FACE`** (3-D lip-synced head), **`HUMANOID`**, **`VORTEX`**, and **`3D SPHERE`**. | Switching swaps pre-allocated renderers in memory with zero restart. |
| **Cinematic Boot (`gui/boot.py`)** | 5.4-second holographic iris boot splash with system check readout before fading smoothly into the main HUD. | Pure `QPainter` vector primitives, no video decoder overhead at startup. |
| **Liquid-Glass Chrome (`gui/fx.py`, `gui/widgets.py`)** | Frosted translucent rounded glass panels, dual-tone aurora backdrop, crisp hover feedback, and bundled `Outfit` typography (`gui/assets/fonts/`). | Cached gradients and static layer painting keep idle CPU draw low. |

---

### 🧭 Smart 74-Agent Auto-Router (`core/tasks/router.py`)

Dropping dozens of specialist `.md` agent profiles into `agents/` created three real failures in earlier versions:

1. **Gemini only knew two names:** `actions/background_tasks.py` hardcoded `agent: researcher | general`, leaving 72 specialists invisible unless the user remembered exact slugs.
2. **Every typo or vague request silently fell back to `general`:** `profiles.get(agent) or profiles.get("general")` discarded partial matches (`"ui designer"`, `"pentest"`) without trying to resolve them.
3. **Community `.md` agents broke silently:** `core/tasks/agents.py` capped names at 32 characters (skipping profiles like `secrets-credential-hygiene-engineer` and `ai-generated-code-security-auditor`), used non-recursive `glob("*.md")` (missing nested category subfolders), and dropped Claude-style tool names (`WebSearch`, `WebFetch`, `Read`, `Write`), leaving specialists with **zero usable tools**.

Mark LX fixes all three in code — with **zero LLM prompt bloat**:

| Metric | Before (Mark LIX) | After (Mark LX Smart Router) |
| :--- | :--- | :--- |
| **Discovered `.md` agents (nested subfolders)** | 2 (`general`, `researcher`) | **74 / 74** (recursive `rglob`, 64-char slugs, UTF-8 BOM safe) |
| **Agents with verified sandboxed tools** | Dropped non-exact tool names | **74 / 74** (alias map + safe non-empty web/notes/file fallback) |
| **Routing latency (BM25F local)** | N/A (manual exact match) | **0.03 – 1.98 ms / query** (~0 MB extra RAM) |
| **Routing benchmark (14 English + Hinglish probes)** | 2 / 14 (fell back to `general`) | **14 / 14 matched** (exact specialists + clean `general` retention) |

**How the router works under the hood:**

* **Field-Weighted BM25F:** Indexes every loaded agent profile by weighted fields — `name` (`4.0×`) > `title` (`3.0×`) > `description` (`2.0×`) > `instructions` excerpt (`0.6×`) — using canonical single-token stemming and English + Hinglish query-side domain synonyms (`paisa`/`budget`/`cashflow` → `fp-a-analyst`, `owasp`/`sqli`/`pentest` → `penetration-tester` / `application-security-engineer`, `pull request` → `code-reviewer`).
* **Multi-Term & Name-Title Evidence Gate:** Prevents single accidental homonyms (e.g., *"packing checklist for my train trip"* colliding with *"AI training datasets"*) from hijacking everyday tasks — generic tasks stay cleanly on `general`, while genuine domain requests route to the exact specialist.
* **Optional RAM-Aware FastEmbed Dense Channel:** If `semantic-router` is installed **and** available system RAM is `>= 1.4 GB`, lazily embeds agent profiles with `BAAI/bge-small-en-v1.5`, caches normalized vectors to disk with a SHA-256 fingerprint (`memory/tasks/agent_router_vectors.npz`), and fuses dense + BM25F scores via **Reciprocal Rank Fusion (RRF)**. On tight-RAM machines, BM25F runs alone with zero boot delay.
* **Progressive Disclosure (`actions/background_tasks.py`):** Defaults to `agent="auto"` instead of stuffing 74 descriptions into Gemini Live's system prompt; `action="agents"` accepts an optional `query="..."` keyword filter to inspect top matching specialists on demand.
* **Strict Sandbox Enforced in Code (`core/tasks/tools.py`):** Maps safe read/write/web aliases (`WebSearch` → `search_web`, `WebFetch` → `fetch_page`, `Read` → `file_processor`, `Write` → `write_file`), keeps `Bash`/shell tools blocked, and enforces the web-vs-private-memory isolation boundary.

---

### 📞 Hardened WhatsApp Desktop & Web (`plugins/_whatsapp_core.py`)

Verified live on Windows 10 against Microsoft Store WhatsApp Desktop and Playwright WhatsApp Web:

* **Fixed `"the WhatsApp window has no usable rectangle"`:** Modern WinUI/WebView2 WhatsApp creates hidden `0×0` helper windows and parks minimized windows off-screen. `_pick_windows()` now filters out `< 120×120` helper shells, `_each_button()` and `diagnose()` auto-restore minimized (`IsIconic`) windows via `SW_RESTORE`, and `GetWindowRect` serves as a clean fallback when UI Automation returns an empty bounding box.
* **Fixed Windows Chrome / Edge / Brave / Vivaldi detection for WhatsApp Web:** `_installed_chromium()` previously only checked Linux CLI names on `PATH` (`shutil.which("google-chrome")`), failing on Windows even when Chrome and Edge were installed. It now inspects `Program Files`, `Program Files (x86)`, `LocalAppData`, and Windows Registry `App Paths`.
* **Verified send & call confirmation:** Messages (`send_message`) and calls (`whatsapp_call`) still read back the open chat header before acting and confirm the message box emptied (`verified=true`), never claiming a blind keystroke succeeded.

---

### 🔍 Quota-Safe Web Search & 11-Key Rotating Gemini Pool

* **Stopped `web_search` from burning all 11 Gemini API keys:** On the free tier, Gemini's `google_search` grounding tool has a tiny separate quota that quickly returns `429 RESOURCE_EXHAUSTED`. Previously, `core/gemini.py` caught every `429` internally and returned `None`, causing `actions/web_search.py` to raise `"every Gemini model on the ladder failed"` — a string without `"429"`, so the 15-minute circuit breaker **never tripped**, and a single web search rotated through **all 11 keys × 6 models** and put the entire pool into cooldown.
* **DDG-First + Single-Key Grounding Guard:** `search`, `news`, `research`, `price`, and `compare` now query fast, free **DuckDuckGo (`ddgs`) first** (zero Gemini quota spent). Gemini grounding runs only as an empty-result backup, pinned to **one key** (`gemini._call_once`), with a repaired 15-minute circuit breaker that catches `"every Gemini model on the ladder failed"` and `"out of quota"`.
* **Unified 11-Key Pool Across Vision & Hub Plugins:** `maheshwar_vision.py`, `stark_vision.py`, `holodex_hub.py`, and `_jarvis_api_fallback.py` were upgraded off retired `gemini-2.0-flash` / `gemini-2.5-flash*` models onto active `gemini-3.5-flash-lite` / `gemini-3.5-flash` / `gemini-3.8-flash` rungs and wired into `core.gemini.api_key()`.

---

### 📊 Observability, Low-RAM Power Profiles & CI Quality Gate

* **Silent Run Trace (`core/trace_log.py` + `plugins/usage_report.py`):** Every plugin execution is timed in milliseconds and recorded quietly with zero UI prompts and zero exception leakage. Ask *"usage report"* anytime to hear your most-used, slowest, and failing tools.
* **One-Command Power Profile (`plugins/power_profile.py`):** Say *"lite mode"* to disable heavy webcam, vision, and 3-D plugins on low-RAM laptops while remembering exactly which ones were active; say *"full power mode"* to restore your exact prior state.
* **6 Core Markdown Skills (`skills/` + `core/skills_engine.py`):** Ready-to-use structured engineering skills — `code-review`, `debugging`, `git-workflow`, `performance-profiler`, `security-review`, and `test-writing`.
* **Automated Quality Gate (`tools/ci_check.py` + `.github/workflows/ci.yml`):** Runs with zero third-party packages on every push and pull request — verifying Python syntax across 600+ files, checking every local import against real files, validating every public plugin's `PLUGIN` + `run()` contract, scanning for leaked API keys/tokens, and executing `python -m unittest core._mark60_tests -v`.

---

### 🩹 Fixes in Mark LX

* **`web_search.py` circuit breaker never tripped:** `gemini.call()` swallowed `429` text before `web_search` saw it, burning all 11 API keys on every search. Fixed breaker matching, switched search modes to DDG-first, and pinned grounding backup to a single key.
* **WhatsApp Web failed on Windows despite Chrome/Edge being installed:** `_installed_chromium()` only looked for Linux binaries on `PATH`. Added Windows `Program Files`, `LocalAppData`, and Registry `App Paths` lookup.
* **WhatsApp Desktop failed with `"no usable rectangle"`:** Hidden `0×0` WinUI windows and minimized states aborted UI Automation scans. Filtered tiny helper windows, added `SW_RESTORE`, and added `GetWindowRect` fallback.
* **72 specialist agents silently skipped:** `core/tasks/agents.py` used non-recursive `glob("*.md")` and rejected names longer than 32 characters. Restored recursive `rglob`, widened slug validation to 64 characters, and added UTF-8 BOM handling.
* **`pc_electricity_cost.py` crashed when updating tariff:** Imported non-existent `set_plugin_setting`; replaced with `save_plugin_config`.
* **`connected_apps.py` crashed on invocation:** Guarded missing optional `core.connected_apps` backend with a clean `outcome.failed()` reply and disabled it by default in `api_keys.example.json`.
* **`gesture_control.py` rejected at boot:** Restored valid `PLUGIN` dict and `run()` entrypoint (`0 rejected` plugins).
* **Retired Gemini 2.x models inside Vision & Fallback plugins:** Replaced `gemini-2.0-flash` / `gemini-2.5-flash*` with `gemini-3.5-flash-lite` / `gemini-3.5-flash` / `gemini-3.8-flash` wired to `core.gemini.api_key()`.
* **HUD toggle button & log repeated `"deck core"` for new faces:** Updated `gui/window.py` labels for all 9+ avatars (`Oracle Holo`, `Real Holo`, `Sun Orb`, `VFX Nova`, `Arc Core`, `Reactor Core`, `Humanoid`, `Vortex`, `3D Sphere`, `Animated Face`).
* **Privacy & secret hygiene:** Scrubbed hardcoded personal phone numbers from `whatsapp_call.py` and `telegram_call_overlay.py`, moved user data to `%LOCALAPPDATA%\JarvisAI` with automatic legacy migration, and verified 0 secret leaks across the entire repository.

---

## 🚀 Capabilities

### Complete Feature Overview

| Feature | Description |
| :--- | :--- |
| **🔍 V8 Floating Screen Lens** | Always-on-top screen overlay — hold `Right Shift` + drag to circle anything over Chrome, VS Code, or Desktop to ask, quiz, diagram, or get click-by-click help (`Esc` clears) |
| **✦ ORACLE Hologram Face** | Additive cyan-gold holographic bust (`gui/oracle.py`) with voice-reactive golden core flares, shockwaves, neural circuit pulses, cyan orbits, and adaptive CPU FPS guard |
| **🎨 9+ Live HUD Avatars** | Switch live in `LOOK → CENTRE`: `ORACLE`, `REAL`, `SUN`, `VFX`, `ARC CORE`, `REACTOR`, `FACE`, `HUMANOID`, `VORTEX`, and `3D SPHERE` |
| **🪟 Liquid-Glass HUD & Boot** | 5.4 s holographic iris boot splash, frosted glass panels, dual-tone aurora backdrop, ring gauges, network sparkline, and bundled `Outfit` font |
| **🧭 74-Agent Auto-Router** | Hybrid BM25F + optional FastEmbed RRF router (`< 1 ms`) across 74 specialist Markdown agents in `agents/` (engineering, security, UI/UX, finance, marketing, product, research) |
| **🧵 Sandboxed Background Tasks** | Long work runs beside the conversation — checkpointed per step, resumed after restarts, steerable by voice, enforced read/web/file sandbox |
| **🔬 Cited Deep Research** | `researcher` agent plans sub-questions, reads pages in full, verifies every quote against saved page text in code, and writes a cited Markdown report to `reports/` |
| **📞 Verified WhatsApp Desktop & Web** | Places voice/video calls, handles incoming calls (`whatsapp_guard`), and sends verified messages (`send_message`) via Windows UI Automation or Playwright WhatsApp Web |
| **🔍 Quota-Safe Multi-Mode Search** | `search`, `news`, `research`, `price`, and `compare` — fast DuckDuckGo (`ddgs`) first with a single-key 15-minute Gemini grounding circuit breaker |
| **🔑 11-Key Rotating Gemini Pool** | Automatic failover across `gemini_api_key` + `gemini_fallback_keys` with measured model ladder (`core/gemini.py`) and per-error cooldowns |
| **📊 Run Trace & Usage Report** | Silent millisecond execution tracing (`core/trace_log.py`) — ask *"usage report"* to inspect slowest, busiest, or failing plugins |
| **⚡ Low-RAM Power Profiles** | *"lite mode"* suspends heavy camera/3-D/vision plugins for 8 GB RAM laptops; *"full power mode"* restores your exact setup |
| **📚 Study & Exam Suite** | Interactive quizzes, flashcards, mindmaps, problem solver, spaced repetition, study guard, and Pomodoro timer rendered directly on the HUD |
| **👁️ Tactical Vision & Media** | Live screen/webcam vision (`maheshwar_vision`, `stark_vision`, `vision_ultra`), HUD video player (`yt-dlp`), media/audio downloader, and PDF/DOCX/Excel generation |
| **🛡️ Cyber, Network & OS Suite** | `windows_advanced` (silent backend APIs + UIA/PowerShell), `network_radar` (Wi-Fi/LAN/ports), `yara_scanner`, `osint_hub`, `github_sentinel`, and `deep_coder_agent` |
| **🪟 Windows by App Name** | Minimise, maximise, snap left/right, move monitors, per-app volume, and polite close (`window_control`) — never targets JARVIS's own process tree |
| **🔎 Apps by Real Name** | Matches installed Start Menu & Store apps by meaning across languages instead of blind Start-menu typing |
| **🗓️ Routines & Quiet Hours** | Unified scheduler for briefings, check-ins, news watches, reminders, and recurring background tasks with quiet-hours respect |
| **🧑‍🎤 Lip-Sync & Facial Acting** | ~50 mouth shapes/sec from audio formants + transcript via Unicode reduction, natural blinking, gaze tracking, and status expressions |
| **🎙️ Real-Time Voice & Wake Word** | Ultra-low-latency Gemini Live streaming, local offline `"Hey Jarvis"` wake word, global `Ctrl+Space` Push-to-Talk, and self-calibrating echo guard |
| **🔌 Bring Your Own Stack** | Switch live in `ENGINE & PROVIDERS` to Ollama, LM Studio, Groq, OpenAI, OpenRouter, DeepSeek, Mistral, xAI + offline CPU Whisper STT & ~50-language Piper TTS |
| **🧠 Unlimited Recallable Memory** | Local `long_term.json` with budgeted prompt core + on-demand millisecond `recall_memory` search + one-click Memory Panel management |
| **↩️ Shared Undo & Real Confirmation** | Reverses file moves/renames/writes/desktop organization and volume/brightness/dark-mode changes; irreversible power/Wi-Fi/call actions require an on-screen UI confirmation button |
| **📱 Local Phone Remote Dashboard** | Control JARVIS from your phone via QR pairing (`dashboard/`), rate-limited PBKDF2 login, optional HTTPS + AES-256-GCM |
| **🧩 Modular 66 Actions + 94 Plugins** | Self-describing `actions/` (OS & core control) and drop-in `plugins/` (isolated crash handling, lazy imports, per-plugin settings UI) |
| **✅ Built-In CI Quality Gate** | `tools/ci_check.py` + `core._mark60_tests` run locally and in GitHub Actions to block syntax, import, contract, and secret-leak regressions |

---

## 📦 Built on the Mark LV–LIX Architecture

Mark LX preserves every measured architectural guarantee established across earlier Marks:

* **Verified Outcomes (`core/outcome.py`):** Every tool reports `done` (read back from the system), `unverified`, `failed`, `ask`, or `started` — never announcing a blind keystroke as a confirmed success.
* **Untrusted Content Boundary:** Web pages, emails, calendar events, and local documents arrive wrapped as `<<<UNTRUSTED>>>` data with defanged closing markers so prompt injection inside external text is reported rather than obeyed.
* **Lazy Third-Party Loading (`core/lazyimport.py`):** Heavy libraries (`pyautogui`, `cv2`, `pyperclip`, `yt-dlp`, `openwakeword`) are checked via `find_spec` and imported only on first use, keeping cold boot fast (~3.6 s to live session on Windows 10).
* **Measured Audio Device Probing (`core/audio_devices.py`):** Automatically probes host APIs per direction on silence at boot (landing on DirectSound input + MME output on Windows), deduplicates pseudo-devices, and stores user choices by device name rather than shifting indices.
* **Hardware-First Local Fallback (`providers/`):** `localhost` normalized to `127.0.0.1`, `<think>…</think>` reasoning blocks stripped on the stream before TTS, dual tool-count + character-size budgets for small local models, and language-following Piper voices across ~50 languages.
* **Face Lock & Salted PBKDF2 PIN (`core/inputlock.py`):** Locks mic, wake word, routines, and phone dashboard until recognized by camera or unlocked via salted PBKDF2 PIN hash.

---

## 🗺️ Mark Roadmap

| Mark | Focus |
| :--- | :--- |
| **XLIX – LI** | Auto-start · clipboard intelligence · session memory · background monitoring · plugin system · unlimited sessions |
| **LII – LIV** | Voice picker · live theming · recallable memory · undo · real UI confirmation · audio device probing · session resumption · wake word · Gemini 3.1 Flash Live · holographic lip-synced avatar · push-to-talk · self-echo guard |
| **LV** | Video on the HUD (dual-stream sync) · 9-model measured Gemini ladder with 503/504 cooldowns · split drawers · lazy plugin discovery |
| **LVI** | Plug-and-play `providers/` (Ollama / Groq / OpenRouter / OpenAI) · offline Whisper + Piper in ~50 languages · tool budgets · verified tool outcomes · close app by name · untrusted-content boundary · hardened phone dashboard |
| **LVII** | Background tasks with disk checkpoints · Markdown agents · cited deep research with code-verified quotes · unified routines & quiet hours · modular `gui/` package · 3-D reactor core |
| **LVIII** | Tool-selection accuracy bench (90 % → 99–100 %) · `window_control` by app name · installed-apps matching · living HUD + Arc Core + Appearance panel · Face Lock + PIN · MET Norway real weather |
| **LIX** | MCP tool bridge · action approval policy · presence & conversation history · multi-channel integrations · expanded study & desktop suites |
| **LX (60) — Maheshwar Edition** | **V8 Floating Screen Lens** · **Liquid-Glass HUD & 5.4 s Boot Splash** · **Custom ORACLE Glowing Hologram Face** · **Hybrid 74-Agent BM25F/RRF Auto-Router** · **Hardened Windows WhatsApp Desktop & Web** · **DDG-First Quota-Safe Search + 11-Key Pool Guard** · **Run Trace & Power Profile (`lite`/`full`)** · **6 Core Skills & Automated CI Quality Gate** |

---

## ⚡ Quick Start

```bash
git clone https://github.com/Maheshwar-labs/JARWIS-MARK-60.git
cd JARWIS-MARK-60
pip install -r requirements.txt
```

1. **Configure your API key:**
   * Copy `config/api_keys.example.json` to `config/api_keys.json` and enter your free Gemini API key (you can also add backup keys in `"gemini_fallback_keys": [...]`), **or** launch directly and paste it in **SETUP** on first run.
   * `config/api_keys.json` is strictly `.gitignore`d and never committed.
2. **Launch J.A.R.V.I.S.:**
   ```bash
   python main.py
   ```
3. **Run the built-in quality gate & unit tests:**
   ```bash
   python tools/ci_check.py
   python -m unittest core._mark60_tests -v
   ```

> **Tip for 8 GB RAM / CPU-only laptops:** Say *"lite mode"* anytime to pause heavy camera/3-D plugins, and *"full power mode"* to turn them back on.

---

## 📋 Requirements

| Requirement | Details |
| :--- | :--- |
| **OS** | **Windows 10 / 11** (primary, full UI Automation, Screen Lens & WhatsApp Desktop support). macOS and Linux (X11) supported for core voice, tools, and WhatsApp Web. |
| **Python** | **3.11, 3.12, or 3.13** (verified on Python 3.13.x on Windows 10) |
| **Hardware / RAM** | **No dedicated GPU required.** Tested on Intel Core i3 (5th Gen) + 8 GB RAM + integrated graphics. All avatars (`ORACLE`, `REAL`, `REACTOR`, `FACE`, `SPHERE`) render smoothly on CPU. |
| **Audio** | Microphone + speakers/headphones (selectable and testable by name in **SETUP → AUDIO DEVICES**) |
| **API Key** | Free Gemini API key from [Google AI Studio](https://aistudio.google.com/) (or zero-key local mode via **ENGINE & PROVIDERS** with Ollama + Whisper + Piper) |
| **WhatsApp Desktop / Web** | Windows WhatsApp Desktop (`pywinauto`, `comtypes`, `pyautogui`, `pyperclip`) or Chromium/Chrome/Edge/Brave/Vivaldi + `playwright` for WhatsApp Web |
| **Media & Vision (optional)** | `yt-dlp` for HUD YouTube playback & media downloads; `opencv-python` + webcam for Face Lock, Gesture Control & Vision plugins (`models/` ship ONNX weights locally) |
| **Semantic Agent Routing (optional)** | BM25F works out of the box with zero extra packages (`< 1 ms`). Install `semantic-router` + `fastembed` to automatically enable RRF dense vector fusion when `>= 1.4 GB` RAM is free |

---

## 🗂️ Project Structure

```text
JARWIS-MARK-60/
├── main.py                      # Core async voice session, Gemini Live loop, audio I/O & tool dispatch
├── ui.py                        # JarvisUI facade — bridges worker threads safely to the Qt main thread
├── requirements.txt             # Python dependencies
├── .gitignore                   # Blocks API keys, WhatsApp sessions, OAuth tokens, DBs & personal memory
├── .github/workflows/ci.yml     # Automated GitHub Actions CI (ci_check.py + unit tests)
├── tools/
│   └── ci_check.py              # Zero-dep quality gate: syntax, local imports, plugin contract & secret scan
├── gui/                         # Liquid-Glass HUD & software-rendered visual engines
│   ├── oracle.py                # Custom ORACLE additive glowing hologram bust + voice-reactive FX
│   ├── boot.py                  # 5.4-second holographic iris cinematic boot splash
│   ├── hud.py                   # Central HUD canvas — backdrop, 9+ avatars, waveform & state
│   ├── brain_core.py            # Humanoid, Vortex & 3D Neural Sphere particle renderers
│   ├── photo.py                 # REAL photographic hologram renderer
│   ├── reactor.py               # 3-D depth-cued reactor core
│   ├── look.py                  # Dock, numbered HUD modules & live Appearance panel (LOOK → CENTRE)
│   ├── fx.py                    # Frosted glass, aurora backdrop & animation helpers
│   ├── widgets.py               # Ring gauges, sparkline, transcript log, task & routine rows
│   ├── window.py                # MainWindow — layout, drawers, pop-up framing & HUD toggle labels
│   ├── lock_screen.py           # Face Lock overlay & salted PBKDF2 PIN unlock
│   ├── overlays.py              # Setup, customise, memory, plugins & audio device panels
│   ├── providers_panel.py       # ENGINE & PROVIDERS live configuration UI
│   ├── metrics.py               # CPU / RAM / GPU / disk / network telemetry
│   └── assets/                  # oracle_face.jpg, holo_scene.jpg, bundled Outfit fonts
├── core/
│   ├── gemini.py                # Unified 11-key rotating pool, measured model ladder & cooldowns
│   ├── trace_log.py             # Silent per-plugin execution timing & error telemetry
│   ├── skills_engine.py         # Markdown SKILL.md discovery & execution engine
│   ├── prompt.txt               # Runtime system prompt & bold Creator Identity (Maheshwar)
│   ├── tasks/                   # Sandboxed background task engine + 74-Agent Auto-Router
│   │   ├── router.py            # Field-weighted BM25F + RAM-aware FastEmbed RRF specialist router
│   │   ├── agents.py            # Recursive agents/**/*.md loader (64-char slugs, BOM-safe)
│   │   ├── engine.py            # Queue, worker loop, checkpoints, resume, cancel / finish / steer
│   │   ├── research.py          # Multi-stage deep research with code-verified source quotes
│   │   ├── tools.py             # Enforced sandbox + safe Claude-style tool alias mapping
│   │   ├── web.py               # Full page/PDF fetcher with private-IP & redirect guards
│   │   ├── brain.py             # Vendor-neutral tool-calling turn runner
│   │   ├── store.py             # Atomic on-disk task checkpoints
│   │   └── desktop.py           # Startup agent discovery & voice/panel result delivery
│   ├── routines/                # Unified schedule engine (rules, triggers, lateness, quiet hours)
│   ├── outcome.py               # done / unverified / failed / ask / started + UNTRUSTED wrapper
│   ├── avatar.py                # Software-rendered 3-D lip-synced head & viseme engine
│   ├── audio_devices.py         # Measured per-direction host API probing & device resolution
│   ├── confirm.py               # UI-issued confirmation tokens for irreversible actions
│   ├── undo.py                  # Shared undo stack for files & OS settings
│   ├── plugin_loader.py         # Drop-in plugin discovery, validation & crash isolation
│   ├── action_loader.py         # Core bundled action loader
│   ├── lazyimport.py            # Deferred heavy imports for fast startup
│   └── qt/                      # Unified PyQt6 binding layer for app & plugins
├── actions/                     # 66 built-in core actions (computer, web, office, study, MCP)
│   ├── web_search.py            # DDG-first multi-mode search + 15-min single-key grounding breaker
│   ├── background_tasks.py      # Progressive-disclosure specialist launcher (agent="auto" + search)
│   ├── send_message.py          # Verified WhatsApp messaging + multi-platform dispatch
│   ├── window_control.py        # Named-app window management & per-app volume
│   ├── open_app.py              # Semantic installed-app launcher with self-protection
│   ├── computer_settings.py     # Verified volume, brightness, Wi-Fi & power control
│   ├── file_controller.py       # File operations wired into shared undo stack
│   ├── video_player.py          # Dual-stream HUD video player (YouTube / local / URL)
│   └── …                        # 58 more built-in actions (study, PDF/DOCX, browser, routines, MCP)
├── plugins/                     # Modular drop-in plugins (all validated by ci_check.py)
│   ├── screen_lens.py           # V8 Floating Screen Lens (Right Shift + drag anywhere)
│   ├── _whatsapp_core.py        # Hardened Windows UIA Desktop + Windows Chrome/Edge Web driver
│   ├── whatsapp_call.py         # Verified WhatsApp voice/video calling + _self_check diagnostics
│   ├── whatsapp_guard.py        # Incoming WhatsApp call screening & auto-reply
│   ├── power_profile.py         # One-command lite / full RAM profile switcher
│   ├── usage_report.py          # Voice/panel report from core/trace_log.py
│   ├── maheshwar_vision.py      # Tactical screen/webcam vision wired to 11-key Gemini pool
│   ├── windows_advanced.py      # Silent Windows backend APIs, UIA & PowerShell control
│   ├── gesture_control.py       # Air-gesture media, volume & interrupt control
│   ├── face_lock.py             # Webcam face recognition lock + PIN fallback
│   ├── network_radar.py         # Wi-Fi, LAN subnet scan & open port monitor
│   └── …                        # 80+ additional modular plugins
├── agents/                      # 74 Markdown specialist agent profiles (general, researcher + 72 specialists)
├── skills/                      # 6 core Markdown skills (code-review, debugging, git, perf, security, tests)
├── providers/                   # Optional local/third-party STT, LLM & TTS engines
├── dashboard/                   # Local QR-paired phone control server (FastAPI + uvicorn)
├── locales/                     # Multi-language UI & prompt string tables
├── models/                      # Local ONNX vision models (YuNet, SFace, MediaPipe Hands)
└── config/
    └── api_keys.example.json    # Safe starter template — copy to api_keys.json locally
```

---

## 🙏 Third-Party Assets

| Asset | Source | License |
| :--- | :--- | :--- |
| `core/face_model.obj` | MediaPipe canonical face model (468 vertices) | Apache License 2.0 |
| `models/face/face_detection_yunet_2023mar.onnx` | OpenCV Model Zoo — YuNet face detection | MIT |
| `models/face/face_recognition_sface_2021dec_int8.onnx` | OpenCV Model Zoo — SFace face recognition | Apache License 2.0 |
| `models/hands/*.onnx` | OpenCV Model Zoo — MediaPipe palm & hand pose | Apache License 2.0 |
| `gui/assets/fonts/Outfit-*.ttf` | Outfit variable/static geometric typeface | SIL Open Font License 1.1 |

---

## 🔒 Your Data & Privacy

Everything stays on your computer. There is no external JARVIS cloud account, no telemetry server, and no hardcoded personal credentials anywhere in this repository.

| Data | Local Location | Notes |
| :--- | :--- | :--- |
| **API keys & plugin credentials** | `config/api_keys.json` | Plaintext local file (git-ignored). Treat like a password file. |
| **WhatsApp Web session** | `config/whatsapp_web/` | Persistent Chromium profile (git-ignored). Never commit this folder. |
| **Dashboard TLS certs** | `config/certs/` | Generated locally only when `"dashboard_https": true` (git-ignored). |
| **Long-term memory** | `memory/long_term.json` | Delete to reset everything remembered about you (git-ignored). |
| **Background tasks & router cache** | `memory/tasks/` | Step checkpoints & optional `agent_router_vectors.npz` (git-ignored). |
| **Research reports** | `reports/` | Plain Markdown reports generated by background agents (git-ignored). |
| **Routines & quiet hours** | `memory/routines.json` | Editable locally or via voice (git-ignored). |
| **Unlock PIN** | `config/api_keys.json` (`lock_pin`) | Stored strictly as a salted PBKDF2 hash — never plaintext. |

> **Automated Secret Protection:** Every push runs `tools/ci_check.py`, which scans all source, config, and Markdown files for Google, OpenAI, Groq, GitHub, Slack, and Telegram token patterns and fails CI immediately if any secret is ever staged.

---

## ⚠️ License

Licensed under the **MIT License** — see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).  
**Copyright (c) 2026 Maheshwar.**

---

## 👤 Creator & Maintainer

**Created, Customized & Maintained by [Maheshwar](https://github.com/Maheshwar-labs)**  
Repository: **[https://github.com/Maheshwar-labs/JARWIS-MARK-60](https://github.com/Maheshwar-labs/JARWIS-MARK-60)**

⭐ Star the repository if you find **J.A.R.V.I.S. Mark LX (60)** useful!
