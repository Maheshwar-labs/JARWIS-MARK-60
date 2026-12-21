# J.A.R.V.I.S. Mark 60 V8 — Maheshwar Edition

<div align="center">

### **Created, Architected & Engineered by [Maheshwar](https://github.com/Maheshwar-labs)**

[![Creator](https://img.shields.io/badge/Creator-Maheshwar-00d4ff?style=for-the-badge)](https://github.com/Maheshwar-labs)
[![Version](https://img.shields.io/badge/Build-Mark%2060%20V8-ffb428?style=for-the-badge)](#highlights)
[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-3776ab?style=for-the-badge)](#quick-start)
[![License: MIT](https://img.shields.io/badge/License-MIT-2ee6a6?style=for-the-badge)](LICENSE)

**A Real-Time Multimodal Voice, Vision, Liquid-Glass HUD & Autonomous Multi-Agent Desktop Assistant for Windows — Built to Run Smoothly Even on 8 GB RAM / CPU-Only Machines.**

</div>

---

## Creator Identity

> **J.A.R.V.I.S. Mark 60 V8** is independently designed, customized, and maintained by **Maheshwar** ([GitHub: @Maheshwar-labs](https://github.com/Maheshwar-labs)).
> All visual engine upgrades (V8 Floating Screen Lens, Liquid Glass UI, custom ORACLE Hologram Face), the 74-Agent Hybrid Auto-Router, Windows WhatsApp/Plugin repairs, and low-RAM optimizations are authored for this edition.

---

## Highlights

* **V8 Floating Screen Lens Engine (`plugins/screen_lens.py`):** Always-on-top glowing holographic orb over Chrome, VS Code, and Desktop. Hold **Right Shift + drag** to circle anything on screen to ask questions, generate interactive quizzes, draw live diagrams/3D models, or get step-by-step on-screen click guidance (`Esc` clears).
* **Liquid Glass HUD + Cinematic Boot (`gui/boot.py`, `gui/fx.py`, `gui/widgets.py`):** 5.4-second holographic iris boot splash, frosted rounded glass panels, dual-tone aurora backdrop, and bundled `Outfit` typography.
* **Custom ORACLE Glowing Hologram Face (`gui/oracle.py`) + 9 Live Avatars:** CPU-friendly additive holographic bust with voice-reactive golden core flares, shockwave ripples, neural circuit pulses, and cyan orbital comets — alongside `REAL`, `SUN`, `VFX`, `ARC CORE`, `REACTOR`, `FACE`, `HUMANOID`, `VORTEX`, and `3D SPHERE` in **LOOK → CENTRE**.
* **Smart Multi-Agent Auto-Router (`core/tasks/router.py`):** Field-weighted BM25F + optional RAM-aware FastEmbed RRF routing across all installed `agents/**/*.md` specialist profiles (< 1 ms routing, safe tool sandbox, progressive disclosure).
* **Hardened Desktop & Communication Tools:**
  * **WhatsApp Desktop & Web (`plugins/_whatsapp_core.py`, `whatsapp_call.py`, `whatsapp_guard.py`):** Verified Windows UI Automation with auto-restore + automatic Windows Chrome/Edge/Brave discovery for WhatsApp Web.
  * **Quota-Safe Web Search (`actions/web_search.py`):** Fast DuckDuckGo (`ddgs`) first with a 15-minute Gemini grounding circuit breaker so free-tier API pools stay healthy.
  * **Multi-Key Gemini Pool & Multi-Provider Fallback (`core/gemini.py`, `providers/`):** Live voice (`gemini-3.1-flash-live-preview`) + automatic key rotation + Groq / OpenRouter / local Ollama fallback.
* **Observability & Low-RAM Controls:** Silent run trace (`core/trace_log.py`), `power_profile` (`lite` / `full`), and built-in CI quality gate (`tools/ci_check.py`).

---

## Clean Repository Structure

```text
Jarvis-Mark-60-V8/
├── main.py                  # Core async voice session & tool orchestrator
├── ui.py                    # Qt application entry point
├── core/                    # Gemini ladder, avatar engine, tasks + Smart Agent Router
│   └── tasks/               # Background task engine, sandboxed tools & BM25F/RRF router
├── gui/                     # Liquid Glass HUD, V8 Boot Splash, ORACLE Face & Outfit fonts
├── actions/                 # 66 built-in core desktop, search, office & study actions
├── plugins/                 # Modular plugins (Screen Lens, WhatsApp, NetRadar, 3D Brain, Vision)
├── agents/                  # Markdown specialist agent profiles (auto-routed via background_tasks)
├── skills/                  # 6 core Markdown skills (code-review, debugging, git, perf, security, tests)
├── providers/               # Multi-provider LLM / STT / TTS abstraction layer
├── dashboard/               # Local web remote-control dashboard (QR pairing)
├── config/                  # Safe example template (api_keys.example.json) — secrets gitignored
├── tools/ci_check.py        # Syntax, import, plugin-contract & secret-leak CI gate
└── .github/workflows/ci.yml # Automated GitHub Actions CI verification
```

---

## Quick Start

1. **Clone the repository**
   ```bash
   git clone https://github.com/Maheshwar-labs/JARWIS-MARK-60.git
   cd JARWIS-MARK-60
   ```

2. **Install dependencies (Python 3.11 – 3.13 recommended)**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure your API key**
   * Copy `config/api_keys.example.json` to `config/api_keys.json` and add your Gemini API key (or simply launch the app and enter it in the **SETUP** panel).
   * `config/api_keys.json` is strictly `.gitignore`d and never committed.

4. **Launch J.A.R.V.I.S.**
   ```bash
   python main.py
   ```

5. **Run built-in verification & CI checks**
   ```bash
   python tools/ci_check.py
   python -m unittest core._mark60_tests -v
   ```

---

## Security & Privacy

* Zero API keys, OAuth tokens, WhatsApp browser sessions, or personal phone numbers are included in this repository.
* Every push is checked by `tools/ci_check.py` via GitHub Actions to enforce syntax integrity, plugin contracts, and zero secret leaks.

---

## License & Attribution

Licensed under the **MIT License** — see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).  
**Copyright (c) 2026 Maheshwar.**
