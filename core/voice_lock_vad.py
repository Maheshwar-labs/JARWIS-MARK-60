# -*- coding: utf-8 -*-
"""
core/voice_lock_vad.py - Local Silero VAD + Resemblyzer Owner Voice Lock
========================================================================
Layer 0 Pre-STT Audio Gate for Jarvis Mark 60:
  1. Silero VAD (ONNX / Torch): Rejects non-speech background noise (fan, TV hum).
  2. Resemblyzer Speaker Verification: Compares incoming 16kHz audio against
     `config/owner_voiceprint.npy` using cosine similarity. Rejects other people
     talking in the room while letting the owner's voice pass.

Zero-Crash Design:
  - Lazy-loads models on first audio check so Jarvis startup stays instant.
  - If `config/owner_voiceprint.npy` does not exist yet, skips voice lock cleanly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

DOWNLOADS_DIR = Path.home() / "Downloads"
CONFIG_PATH = DOWNLOADS_DIR / "telegram_call_config.json"
DEFAULT_VOICEPRINT_PATH = Path("config") / "owner_voiceprint.npy"


@dataclass(frozen=True)
class VoiceGateResult:
    allowed: bool
    reason: str
    vad_speech: bool
    similarity: float | None = None


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    a = np.asarray(vec_a, dtype=np.float32).ravel()
    b = np.asarray(vec_b, dtype=np.float32).ravel()
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-9:
        return 0.0
    return float(np.dot(a, b) / denom)


def is_voice_lock_enabled(config_path: Path = CONFIG_PATH) -> bool:
    if not config_path.exists():
        return True
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        return bool(data.get("enable_voice_lock", True))
    except Exception:
        return True


class VoiceLockVAD:
    """Fast local Silero VAD + Resemblyzer owner voice verification."""

    def __init__(
        self,
        voiceprint_path: Path = DEFAULT_VOICEPRINT_PATH,
        similarity_threshold: float = 0.68,
        sample_rate: int = 16000,
    ) -> None:
        self.voiceprint_path = Path(voiceprint_path)
        self.similarity_threshold = float(similarity_threshold)
        self.sample_rate = int(sample_rate)

        self._vad_model = None
        self._vad_fn = None
        self._encoder = None
        self._owner_embed: np.ndarray | None = None
        self._loaded_vp_mtime: float = 0.0

    def _load_owner_voiceprint(self) -> np.ndarray | None:
        if not self.voiceprint_path.exists():
            self._owner_embed = None
            return None
        try:
            mtime = self.voiceprint_path.stat().st_mtime
            if self._owner_embed is None or mtime != self._loaded_vp_mtime:
                self._owner_embed = np.load(str(self.voiceprint_path)).astype(np.float32)
                self._loaded_vp_mtime = mtime
            return self._owner_embed
        except Exception:
            return None

    def has_speech(self, audio_f32: np.ndarray, sample_rate: int | None = None) -> bool:
        """Checks if 16kHz float32 audio contains human speech using Silero VAD."""
        sr = sample_rate or self.sample_rate
        arr = np.asarray(audio_f32, dtype=np.float32).ravel()
        if arr.size < int(sr * 0.15):
            return False

        # Quick RMS silence floor check before invoking neural VAD
        if float(np.sqrt(np.mean(arr * arr))) < 0.005:
            return False

        try:
            if self._vad_model is None:
                from silero_vad import get_speech_timestamps, load_silero_vad
                self._vad_model = load_silero_vad(onnx=True)
                self._vad_fn = get_speech_timestamps

            stamps = self._vad_fn(arr, self._vad_model, sampling_rate=sr)
            return len(stamps) > 0
        except Exception:
            # Fallback if ONNX/torch VAD unavailable: rely on RMS energy
            return float(np.sqrt(np.mean(arr * arr))) >= 0.015

    def verify_speaker(self, audio_f32: np.ndarray, sample_rate: int | None = None) -> tuple[bool, float | None]:
        """Returns (is_owner, cosine_similarity) against enrolled owner voiceprint."""
        owner = self._load_owner_voiceprint()
        if owner is None:
            return (True, None)

        sr = sample_rate or self.sample_rate
        arr = np.asarray(audio_f32, dtype=np.float32).ravel()
        if arr.size < int(sr * 0.4):
            # Too short for reliable speaker embedding -> allow through to text/gaze layers
            return (True, None)

        try:
            if self._encoder is None:
                from resemblyzer import VoiceEncoder
                self._encoder = VoiceEncoder("cpu")

            from resemblyzer import preprocess_wav
            wav = preprocess_wav(arr, source_sr=sr)
            if wav.size < int(16000 * 0.35):
                return (True, None)
            emb = self._encoder.embed_utterance(wav)
            sim = cosine_similarity(emb, owner)
            return (sim >= self.similarity_threshold, round(sim, 3))
        except Exception:
            return (True, None)

    def check_audio(
        self,
        audio_f32: np.ndarray | None,
        sample_rate: int | None = None,
        config_path: Path = CONFIG_PATH,
    ) -> VoiceGateResult:
        if audio_f32 is None:
            return VoiceGateResult(True, "no_raw_audio_passed", True, None)

        if not self.has_speech(audio_f32, sample_rate=sample_rate):
            return VoiceGateResult(False, "silero_vad_no_speech", False, None)

        if not is_voice_lock_enabled(config_path):
            return VoiceGateResult(True, "voice_lock_disabled", True, None)

        is_owner, sim = self.verify_speaker(audio_f32, sample_rate=sample_rate)
        if not is_owner:
            return VoiceGateResult(False, "voice_lock_other_speaker", True, sim)

        return VoiceGateResult(True, "voice_lock_verified", True, sim)
