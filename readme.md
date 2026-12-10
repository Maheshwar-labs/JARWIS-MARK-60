# JARVIS Mark 60 - Maheshwar Edition

**The Ultimate Cross-Platform Personal AI Assistant & Neural-Air OS**  
**Created & Engineered by [Maheshwar](https://github.com/Maheshwar-labs)** *(Built on the Mark LIX (59) base architecture)*

[![License: MIT](https://img.shields.io/badge/License-MIT-cyan.svg)](#license)
[![Python 3.11-3.13](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](#requirements)

> **4-Second Demo Clip:** [Click here to watch `demo.mp4`](demo.mp4) *(opens directly in GitHub video viewer)*

A real-time multimodal voice and gesture AI assistant that can **hear, see, speak, track air-gestures, and autonomously control your computer**. Powered by the **Gemini Live API** with multi-provider fallback, local offline engines, and a custom **Neural-Air OS**.

## What is new in Mark 60
- **Run trace (`core/trace_log.py`):** every plugin run is timed and logged silently, with no prompts and no effect on the plugin. Ask *"usage report"* to hear which tools are slow or failing (`plugins/usage_report.py`).
- **Power profile (`plugins/power_profile.py`):** *"lite mode"* switches off the heavy camera, vision and 3D plugins for low-RAM machines; *"full power mode"* restores exactly what it turned off.
- **Skills:** six ready-to-use markdown skills in `skills/` (code review, debugging, git workflow, performance profiling, security review, test writing), loaded by `core/skills_engine.py`.
- **Quality gate:** `python tools/ci_check.py` checks syntax, local imports, the plugin contract and leaked keys; GitHub Actions runs it on every push (`.github/workflows/ci.yml`) together with `python -m unittest core._mark60_tests`.
- **Fixes:** `features/__init__.py` no longer imports modules that did not exist; `mobile_autopilot` now uses Jarvis's own Gemini key pool; user data moved to `%LOCALAPPDATA%\JarvisAI` with automatic migration of the old folder.

## Industry-Grade Upgrades (Maheshwar Edition)
- **JARVIS Neural-Air OS (`jarvis/`):** Spatial pointer engine with One-Euro + Kinematic filtering, Pointer FSM, Win32 input injection, and a click-through Stark HUD Reticle.
- **Maheshwar Omega Command Deck (`plugins/omega_deck.py`):** 5-in-1 lazy-imported HUD (3D Arc Reactor Lab, E.D.I.T.H. Face Scanner, 3D Digital Twin, Global War-Room, 64-Band Sound-Reactive Cyber Core).
- **Multi-Engine HUD Themes:** Live switchable Stark, Quantum, Nova, Sun, and Photo HUDs (`gui/`).
- **Omega DSP & Clap Engine:** Custom audio profiling (`core/omega_dsp.py`, `core/v13_omega_engine.py`) with mic diagnostic & benchmark suites (`tools/`).
- **Core Stability & Guardrails:** Awake-first startup briefing (with Wake Word ON), type-safe monitor alert spam guard, and multi-key fallback UI (`gui/key_fallback.py`).
- **Expanded Ecosystem:** 63+ bundled OS actions and 86+ active plugins including MCP bridges, autonomous dev agents, Telegram Remote, and WhatsApp Call/Guard.

## Mark LIX (59) Base Capabilities
- **Presence Detection:** Idle/lock-screen awareness (no camera) with held updates on return.
- **Conversation Memory:** Locally indexed, searchable chat history (`memory/conversations/`).
- **Background Tasks & Deep Research:** Checkpointed multi-step research with quote verification.
- **Routines, Quiet Hours, Real Undo & Irreversible-Action Gate.**
- **Pluggable Local/Cloud Engines:** Gemini Live, Ollama, Groq, OpenRouter, Whisper STT, and Piper TTS.

## Quick Start
```bash
git clone [https://github.com/Maheshwar-labs/Jarvis-Mark-AI-Assistant.git](https://github.com/Maheshwar-labs/Jarvis-Mark-AI-Assistant.git)
cd Jarvis-Mark-AI-Assistant
python setup.py
python main.py
```

## Credits & License
- **Creator (Maheshwar Edition):** Maheshwar ([Maheshwar-labs](https://github.com/Maheshwar-labs))
- **Creator:** Maheshwar ([Maheshwar-labs](https://github.com/Maheshwar-labs))
- **License:** Licensed under the **MIT License** (see `LICENSE`).

