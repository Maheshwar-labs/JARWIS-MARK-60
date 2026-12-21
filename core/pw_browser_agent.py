"""
core/pw_browser_agent.py — Autonomous Physics Wallah Browser Agent (powered by browser-use 1.0).

Allows MAYA / JARVIS / FRIDAY to perform ANY open-ended task on pw.live autonomously
(e.g. "Arjuna JEE 2027 batch mein Physics ka Rotational Motion Lecture 4 kholo aur DPP open karo")
using your existing local Chrome browser + Gemini API key from config/api_keys.json.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional


def _resolve_gemini_key() -> Optional[str]:
    for env_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_k, "").strip()
        if len(val) > 15:
            return val
    for cfg_path in (Path("config/api_keys.json"), Path("config/jarvis_engine_keys.json")):
        try:
            if cfg_path.exists():
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
                for key_name in ("gemini_api_key", "GEMINI_API_KEY", "api_key"):
                    v = data.get(key_name)
                    if isinstance(v, str) and len(v.strip()) > 15:
                        return v.strip()
                keys = data.get("gemini_keys") or data.get("keys")
                if isinstance(keys, list) and keys and isinstance(keys[0], str):
                    return keys[0].strip()
        except Exception:
            continue
    return None


def run_autonomous_pw_task(task: str, browser_channel: str = "chrome", max_steps: int = 15) -> str:
    """Run an autonomous browser-use 1.0 agent task on Physics Wallah."""
    clean_task = (task or "").strip()
    if not clean_task:
        return "Autonomous PW task ke liye instruction batao (e.g. 'Arjuna Physics lecture 3 kholo')."

    try:
        from browser_use import Agent, Browser
        from browser_use.llm import ChatGoogle
    except Exception as e:
        return (
            f"browser_use dependencies missing ({e}). "
            "Run: pip install pydantic-ai httpx websockets"
        )

    api_key = _resolve_gemini_key()
    if not api_key:
        return "Gemini API key nahi mili (config/api_keys.json ya GEMINI_API_KEY set karo)."

    os.environ.setdefault("GOOGLE_API_KEY", api_key)
    os.environ.setdefault("GEMINI_API_KEY", api_key)

    full_task = (
        "You are controlling Physics Wallah (https://www.pw.live/study/batches) in the user's browser. "
        "Do not log out or change account settings. Complete this request cleanly and stop once done:\n"
        f"{clean_task}"
    )

    try:
        llm = ChatGoogle(model="gemini-2.5-flash", api_key=api_key)
        browser = Browser(browser_channel)
        agent = Agent(task=full_task, llm=llm, browser=browser, max_steps=max_steps)
        history = agent.run_sync()
        final = history.final_result() if hasattr(history, "final_result") else str(history)
        return str(final or "Autonomous PW task completed.")
    except Exception as e:
        return f"Autonomous PW browser agent error: {e}"
