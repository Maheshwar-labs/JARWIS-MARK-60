# -*- coding: utf-8 -*-
"""
core/turn_intelligence.py - Semantic Turn-Taking, Backchannel & Telemetry Engine
================================================================================
Implements 2026 Voice AI Turn-Taking policies:
  - Backchannel Detection: Distinguishes passive acknowledgements ("hmm", "haan",
    "achha", "okay") from true interruptions.
  - Stop-Command Policy (SKIP_TURN): Cleanly yields the floor on "ruk ja / chup /
    bas kar / stop / hold on" without generating robotic filler replies.
  - Interrupted Context Preservation: Injects agent's interrupted utterance into
    the next LLM prompt so conversation stays coherent.
  - Latency Telemetry: Tracks per-stage (STT / LLM / TTS / Total) ms & P50/P95.
"""

from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass

BACKCHANNEL_SET = {
    "hmm", "hm", "hmmm", "haan", "han", "ha", "ji", "ji haan", "achha", "accha",
    "acha", "theek", "theek hai", "thik hai", "ok", "okay", "right", "yeah",
    "yep", "uh huh", "sahi", "sahi hai",
    "हाँ", "हां", "हम्म", "अच्छा", "ठीक", "ठीक है", "जी", "जी हाँ",
}

STOP_COMMAND_PATTERNS = (
    r"\bruk\s*ja(o|iye)?\b",
    r"\bruko\b",
    r"\bchup(\s+ho\s+ja(o)?)?\b",
    r"\bbas\s*(kar(o)?|bhai|jarvis)?\b",
    r"\bstop\b",
    r"\bshut\s*up\b",
    r"\bquiet\b",
    r"\bhold\s*on\b",
    r"\bek\s*(minute|second|min|sec)\b",
    r"\bsuno\b",
    r"रुक\s*जा",
    r"रुको",
    r"चुप",
    r"बस\s*कर",
    r"स्टॉप",
    r"सुनो",
)

_STOP_REGEXES = [re.compile(p, re.IGNORECASE) for p in STOP_COMMAND_PATTERNS]


def normalize_utterance(text: str) -> str:
    cleaned = re.sub(r"[^\w\s\u0900-\u097F]", " ", str(text or "").strip().lower())
    return " ".join(cleaned.split())


def classify_user_utterance(text: str, was_interruption: bool = False) -> str:
    """
    Returns one of:
      - 'EMPTY'       : No usable speech
      - 'STOP_FLOOR'  : User explicitly told Jarvis to stop/wait -> stay silent
      - 'BACKCHANNEL' : Passive acknowledgement during/after speech -> ignore
      - 'NORMAL_TURN' : Process through LLM/Plugin pipeline
    """
    norm = normalize_utterance(text)
    if not norm:
        return "EMPTY"

    words = norm.split()
    if len(words) <= 5:
        for rx in _STOP_REGEXES:
            if rx.search(norm):
                return "STOP_FLOOR"

    if was_interruption and norm in BACKCHANNEL_SET:
        return "BACKCHANNEL"

    if len(words) <= 2 and norm in BACKCHANNEL_SET and was_interruption:
        return "BACKCHANNEL"

    return "NORMAL_TURN"


@dataclass
class InterruptedContext:
    last_agent_utterance: str = ""
    interrupted_at: float = 0.0
    was_interrupted: bool = False

    def record_agent_speech(self, text: str) -> None:
        self.last_agent_utterance = " ".join(str(text or "").split()).strip()[:260]
        self.was_interrupted = False

    def mark_interrupted(self) -> None:
        self.was_interrupted = True
        self.interrupted_at = time.monotonic()

    def build_context_prefix(self) -> str:
        if self.was_interrupted and self.last_agent_utterance and (time.monotonic() - self.interrupted_at) < 25.0:
            self.was_interrupted = False
            return (
                f"[Context: User interrupted you while you were saying: \"{self.last_agent_utterance}\". "
                "Acknowledge naturally only if relevant and answer their new input concisely.]\n"
            )
        return ""


class LatencyTelemetry:
    """Tracks per-turn STT / LLM / TTS / Total latency in milliseconds."""

    def __init__(self, window: int = 50) -> None:
        self._totals: deque[float] = deque(maxlen=window)

    def record_and_format(
        self,
        stt_ms: float,
        llm_ms: float,
        tts_ms: float,
        stt_engine: str,
        llm_engine: str,
    ) -> str:
        total = stt_ms + llm_ms + tts_ms
        self._totals.append(total)
        ordered = sorted(self._totals)
        p50 = ordered[len(ordered) // 2]
        return (
            f"[PERF] STT={stt_ms:.0f}ms({stt_engine}) | "
            f"LLM={llm_ms:.0f}ms({llm_engine}) | "
            f"TTS={tts_ms:.0f}ms | TOTAL={total:.0f}ms (P50={p50:.0f}ms)"
        )
