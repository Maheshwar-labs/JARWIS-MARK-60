"""
core/semantic_study_judge.py — Autonomous Zero-Spam AI Screen Classifier (v5.1 FULL HYPERION)

Solves the YouTube lecture spam problem:
- Hard distractions (Instagram, Reels, Shorts, Discord, Games) -> instant DISTRACTION (0 API cost).
- Clear study apps (VS Code, PyCharm, PDFs, NCERT, Physics Wallah, JEE, Notes) -> instant STUDY (0 API cost).
- Ambiguous YouTube / browser titles -> asks JARVIS/FRIDAY's fast API fallback chain (core.model_router / core.gemini)
  ONCE per unique title, then caches the verdict in memory + disk so a lecture NEVER triggers spam!
"""

from __future__ import annotations

import json
import re
from pathlib import Path

CACHE_FILE = Path("memory/study_semantic_cache.json")

HARD_STUDY = (
    "physics wallah", "rajwant", "jee", "neet", "ncert", "lecture", "one shot",
    "maths", "mathematics", "chemistry", "physics", "organic", "inorganic",
    "calculus", "trigonometry", "rotational", "electrostatics", "thermodynamics",
    "python", "vs code", "visual studio", "pycharm", "github", "stackoverflow",
    "pdf", "notes", "obsidian", "notion", "study", "exam", "pyq", "mock test",
    "unacademy", "vedantu", "khan academy", "coursera", "alpha directorate",
    "command prompt", "cmd.exe", "terminal",
)

HARD_DISTRACT = (
    "instagram", "reels", "youtube shorts", "#shorts", "/shorts/",
    "discord", "snapchat", "valorant", "minecraft", "steam", "epic games",
    "bgmi", "free fire", "netflix", "prime video", "hotstar", "jiocinema",
    "tiktok", "twitch",
)

AMBIGUOUS_PLATFORMS = (
    "youtube", "chrome", "edge", "brave", "firefox", "opera", "reddit", "x.com", "twitter",
)

_MEM_CACHE: dict[str, str] = {}
_CACHE_LOADED = False


def _norm_title(title: str) -> str:
    t = re.sub(r"\s+", " ", (title or "").strip().lower())
    t = re.sub(r"^\(\d+\)\s*", "", t)
    return t[:140]


def _load_cache() -> None:
    global _CACHE_LOADED
    if _CACHE_LOADED:
        return
    _CACHE_LOADED = True
    try:
        if CACHE_FILE.exists():
            data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _MEM_CACHE.update({str(k): str(v) for k, v in data.items()})
    except Exception:
        pass


def _save_cache() -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        items = list(_MEM_CACHE.items())[-300:]
        CACHE_FILE.write_text(json.dumps(dict(items), indent=2), encoding="utf-8")
    except Exception:
        pass


def _ask_llm_semantic(title: str, subject: str = "General") -> str:
    prompt = (
        f"You are an autonomous study focus classifier for an Indian Class 11 JEE/coding student studying '{subject}'. "
        f"Classify this active window title into EXACTLY ONE word: STUDY, DISTRACTION, or NEUTRAL.\n"
        f"Rules:\n"
        f"- Any educational YouTube video, lecture, tutorial, coding, exam prep, or doubt solving = STUDY.\n"
        f"- Any entertainment, vlog, comedy, gaming, music video, meme, gossip, or timepass = DISTRACTION.\n"
        f"- System windows, desktop, blank tab, or unclear = NEUTRAL.\n"
        f"Window title: \"{title}\"\n"
        f"Answer with one word only:"
    )

    try:
        from core import model_router as mr
        reply = str(mr.call(prompt, task="fast") or "").strip().upper()
        for label in ("STUDY", "DISTRACTION", "NEUTRAL"):
            if label in reply:
                return label
    except Exception:
        pass

    try:
        from core import gemini as gm
        reply = str(gm.text(prompt) or "").strip().upper()
        for label in ("STUDY", "DISTRACTION", "NEUTRAL"):
            if label in reply:
                return label
    except Exception:
        pass

    return "NEUTRAL"


def judge_window(title: str, subject: str = "General") -> tuple[str, str]:
    _load_cache()
    norm = _norm_title(title)
    if not norm:
        return "NEUTRAL", "rule"

    if any(k in norm for k in HARD_DISTRACT):
        return "INSTANT_DISTRACT", "rule"
    if any(k in norm for k in HARD_STUDY):
        return "STUDY", "rule"

    if norm in _MEM_CACHE:
        return _MEM_CACHE[norm], "cache"

    if any(p in norm for p in AMBIGUOUS_PLATFORMS):
        verdict = _ask_llm_semantic(title, subject=subject)
        _MEM_CACHE[norm] = verdict
        _save_cache()
        return verdict, "ai_semantic"

    return "NEUTRAL", "rule"
